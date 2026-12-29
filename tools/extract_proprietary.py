#!/usr/bin/env python3
"""Reproduce the mondrian proprietary files from the official Xiaomi OTA.

The lists (`proprietary-files.txt` of sm8450-common and mondrian) name each
closed file with the SHA-256 it has in the OTA pinned by
proprietary/ota-source.json. This tool copies exactly those files into the
vendor repositories and refuses any file whose hash differs.

Entries start with the partition they come from (vendor/, odm/, or system_ext/,
product/ and system/ for the Qualcomm IMS and telephony apps and libraries). The
system image is system-as-root: system/<path> is <image root>/system/<path>.
Sources, in order of preference, per partition:
  --<partition>-dir DIR                  an already extracted partition (--vendor-dir,
                                         --odm-dir, --system_ext-dir, --product-dir, --system-dir)
  --<partition>-image IMG                the partition image (EROFS; needs fsck.erofs)
  --ota ZIP|URL                          the official OTA itself (default: the pinned URLs)

Default layout inside an Android tree:
  device/xiaomi/sm8450-common/proprietary-files.txt -> vendor/xiaomi/sm8450-common/proprietary/
  device/xiaomi/mondrian/proprietary-files.txt      -> vendor/xiaomi/mondrian/proprietary/
  device/xiaomi/mondrian/firmware-files.txt         -> vendor/xiaomi/mondrian/radio/
  device/xiaomi/mondrian/kernel-files.txt           -> vendor/xiaomi/mondrian/kernel/

Firmware lists name raw partition images of the OTA payload (<partition>|<sha256>,
also pinned in ota-source.json). They come from --images-dir (already extracted
images) or the OTA; with --verify-only the OTA payload manifest is checked
without downloading the images.

The kernel list (mondrian/kernel-files.txt) names the stock boot, vendor_boot,
dtbo and vendor_dlkm images the same way; tools/stock_kernel.py turns them into
the kernel layout of vendor/xiaomi/mondrian/kernel (KERNEL_PATH of BoardConfig).

--source JSON pins another official OTA in the same format as
proprietary/ota-source.json (e.g. device/xiaomi/mondrian/miuicamera/ota-source.json,
the Xiaomi 12 OTA of the camera app). With it, only the --list lists given are
read (no firmware or kernel list by default), and --cache may be shared: the
images are named after their own SHA-256.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blob_fixups import apply as apply_fixups, rename_ndk_platform  # noqa: E402
# <file>[:<installed as>][;<extract-utils argument>...]|<sha256>, e.g. ;SYMLINK=<link>
# or ;MODULE_SUFFIX=_vendor; the arguments shape the build rules only. The hash
# is the one of <file> in the OTA; ":<installed as>" places the copy (and the
# build rule extract-utils writes for it) at another path, e.g. an app of the
# product image installed in system_ext.
_PATH = r"(?:vendor|odm|system_ext|product|system)/[A-Za-z0-9_@+.,/-]+"
LINE = re.compile(rf"^({_PATH})(?::({_PATH}))?(?:;[A-Z_]+(?:=[A-Za-z0-9_@+.,/-]+)?)*\|([0-9a-f]{{64}})$")
PARTITIONS = ("vendor", "odm", "system_ext", "product", "system")
FIRMWARE_LINE = re.compile(r"^([a-z0-9_-]+)\|([0-9a-f]{64})$")


@dataclass(frozen=True)
class Entry:
    path: str        # where the copy goes (proprietary/<path>), the key of fixups
    sha256: str      # of the file in the OTA
    section: str
    source: str = ""  # path in the OTA when it differs from path

    @property
    def origin(self) -> str:
        return self.source or self.path


class ListError(ValueError):
    pass


def read_list(path: Path) -> list[Entry]:
    """Parse a proprietary-files.txt; every entry must be inside a section."""
    entries, section, seen = [], None, set()
    for number, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("# === ") and line.endswith(" ==="):
            section = line[6:-4]
            continue
        if line.startswith("#"):
            continue
        match = LINE.match(line)
        if not match:
            raise ListError(f"{path}:{number}: expected '<partition>/<path>[:<partition>/<path>]|<sha256>': {raw!r}")
        if section is None:
            raise ListError(f"{path}:{number}: entry before the first section header")
        source, installed, digest = match.groups()
        target = installed or source
        if target in seen:
            raise ListError(f"{path}:{number}: duplicate entry {target}")
        if installed == source:
            raise ListError(f"{path}:{number}: ':{installed}' repeats the source path")
        seen.add(target)
        entries.append(Entry(target, digest, section, source if installed else ""))
    return entries


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def default_lists() -> list[tuple[Path, Path]]:
    android = ROOT.parents[2]
    pairs = [(ROOT / "proprietary-files.txt", android / "vendor/xiaomi/sm8450-common")]
    mondrian = ROOT.parent / "mondrian/proprietary-files.txt"
    if mondrian.exists():
        pairs.append((mondrian, android / "vendor/xiaomi/mondrian"))
    return pairs


def default_firmware() -> list[tuple[Path, Path]]:
    android = ROOT.parents[2]
    lst = ROOT.parent / "mondrian/firmware-files.txt"
    return [(lst, android / "vendor/xiaomi/mondrian/radio")] if lst.exists() else []


def default_kernel() -> list[tuple[Path, Path]]:
    android = ROOT.parents[2]
    lst = ROOT.parent / "mondrian/kernel-files.txt"
    return [(lst, android / "vendor/xiaomi/mondrian/kernel")] if lst.exists() else []


def read_firmware(path: Path, source: dict, kind: str = "firmware") -> list[tuple[str, str]]:
    """(partition, sha256) of a firmware or kernel list; each must be pinned in ota-source.json."""
    out, seen = [], set()
    for number, line in enumerate(path.read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = FIRMWARE_LINE.match(line)
        if not m or m[1] in seen:
            raise ListError(f"{path}:{number}: malformed or duplicate firmware line: {line}")
        pinned = source["partitions"].get(m[1])
        if not pinned or pinned.get("type") != kind or pinned["sha256"] != m[2]:
            raise ListError(f"{path}:{number}: {m[1]} is not the {kind} image pinned in ota-source.json")
        seen.add(m[1])
        out.append((m[1], m[2]))
    return out


def firmware(location: str | None, source: dict, lists, images: Path | None, verify_only: bool,
             jobs: int, rollback: bool = False) -> list[str]:
    """Copy or extract each listed firmware image; return the problems.

    With `rollback`, every image must also carry the anti-rollback version of
    mondrian's official firmware (tools/firmware_rollback.py).
    """
    problems = _firmware_images(location, source, lists, images, verify_only, jobs)
    if rollback and lists and not problems:
        from firmware_rollback import check  # noqa: E402
        checked = 0
        for _, out, entries in lists:
            for name, _ in entries:
                for path in (out / f"{name}.img", images / f"{name}.img" if images else None):
                    if path is not None and path.is_file():
                        problems += check(path)
                        checked += 1
                        break
        print(f"anti-rollback: {checked} firmware images checked")
    return problems


def _firmware_images(location: str | None, source: dict, lists, images: Path | None,
                     verify_only: bool, jobs: int) -> list[str]:
    problems, from_ota = [], []
    for lst, out, entries in lists:
        for name, digest in entries:
            local = images / f"{name}.img" if images else None
            done = out / f"{name}.img"
            if not verify_only and done.is_file() and sha256(done) == digest:
                continue  # already extracted and verified
            if local and local.is_file():
                if sha256(local) != digest:
                    problems.append(f"hash mismatch: {local}")
                elif not verify_only:
                    out.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(local, out / f"{name}.img")
            else:
                from_ota.append((out, name, digest))
        print(f"{lst}: {len(entries)} firmware images checked")
    if from_ota:
        sys.path.insert(0, str(ROOT / "tools"))
        from ota_payload import Ota, OtaError, rank_urls  # noqa: E402
        errors = []
        for url in ([location] if location else rank_urls(source["ota"]["urls"])):
            try:
                ota = Ota(url, source)
                for out, name, digest in from_ota:
                    part = ota.partitions.get(name)
                    if part is None or part["hash"] != digest:
                        problems.append(f"{name}: not the pinned image in the OTA payload")
                    elif not verify_only:
                        ota.extract(name, out / f"{name}.img", jobs)
                return problems
            except (OtaError, OSError) as error:
                errors.append(f"{url}: {error}")
        problems.append("cannot obtain the firmware: " + "; ".join(errors))
    return problems


def partition_root(name: str, tree: Path) -> Path:
    """The directory list paths of `name` are relative to (system is system-as-root)."""
    return tree / "system" if name == "system" and (tree / "system/build.prop").is_file() else tree


def tree_from_image(image: Path, work: Path, name: str) -> Path:
    if shutil.which("fsck.erofs") is None:
        raise SystemExit("fsck.erofs (erofs-utils) is required to read the EROFS partition image")
    out = work / name
    out.mkdir(parents=True)
    subprocess.run(["fsck.erofs", f"--extract={out}", str(image)], check=True,
                   stdout=subprocess.DEVNULL)
    return out


def cached_image(cache: Path | None, name: str, source: dict) -> Path | None:
    """The cached image of partition `name`, if it is the pinned one."""
    if cache is None:
        return None
    image = cache / f"{name}-{source['partitions'][name]['sha256']}.img"
    if image.is_file() and image.stat().st_size == source["partitions"][name]["size"] \
            and sha256(image) == source["partitions"][name]["sha256"]:
        return image
    return None


def progress_printer(name: str):
    """Report every 10 % (a CI log keeps each line)."""
    last = [-1]

    def report(done, total):
        step = done * 10 // max(total, 1)
        if step != last[0]:
            last[0] = step
            print(f"  {name}: {done}/{total} operations", flush=True)
    return report


def trees_from_ota(location: str | None, source: dict, work: Path, jobs: int,
                   names: list[str], cache: Path | None = None) -> dict[str, Path]:
    sys.path.insert(0, str(ROOT / "tools"))
    from ota_payload import Ota, OtaError, rank_urls  # noqa: E402

    trees, missing = {}, []
    for name in names:
        image = cached_image(cache, name, source)
        if image:
            print(f"  {name}: pinned image from the cache {image}")
            trees[name] = partition_root(name, tree_from_image(image, work, name))
        else:
            missing.append(name)
    if not missing:
        return trees
    errors = []
    for url in ([location] if location else rank_urls(source["ota"]["urls"])):
        try:
            ota = Ota(url, source)
            for name in missing:
                image = work / f"{name}.img"
                ota.extract(name, image, jobs, progress_printer(name))
                if cache is not None:
                    # Keep the verified image (extract() checked its SHA-256 against the pin).
                    cache.mkdir(parents=True, exist_ok=True)
                    kept = cache / f"{name}-{source['partitions'][name]['sha256']}.img"
                    shutil.move(str(image), kept.with_suffix(".tmp"))
                    kept.with_suffix(".tmp").rename(kept)
                    image = kept
                trees[name] = partition_root(name, tree_from_image(image, work, name))
            return trees
        except (OtaError, OSError) as error:
            errors.append(f"{url}: {error}")
    raise SystemExit("cannot obtain the pinned partitions:\n  " + "\n  ".join(errors))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in PARTITIONS:
        p.add_argument(f"--{name}-dir", type=Path)
        p.add_argument(f"--{name}-image", type=Path)
    p.add_argument("--ota", help="official OTA zip path or https URL")
    p.add_argument("--list", action="append", default=[], metavar="LIST=OUTDIR",
                   help="proprietary-files.txt and its vendor repository (default: Android tree layout)")
    p.add_argument("--firmware", action="append", default=[], metavar="LIST=OUTDIR",
                   help="firmware-files.txt and its radio directory (default: Android tree layout)")
    p.add_argument("--kernel", action="append", default=[], metavar="LIST=OUTDIR",
                   help="kernel-files.txt and its kernel directory (default: Android tree layout)")
    p.add_argument("--images-dir", type=Path, help="already extracted OTA partition images (<name>.img)")
    p.add_argument("--verify-only", action="store_true", help="check every file, write nothing")
    p.add_argument("--work", type=Path, help="scratch directory for the OTA partition")
    p.add_argument("--cache", type=Path,
                   help="keep the verified partition images here (<name>-<sha256>.img) and reuse them")
    p.add_argument("--jobs", type=int, default=6)
    p.add_argument("--source", type=Path,
                   help="ota-source.json of another official OTA (default: proprietary/ota-source.json); "
                        "requires --list and disables the default firmware and kernel lists")
    args = p.parse_args()
    if args.source and not args.list:
        p.error("--source requires --list")

    source = json.loads((args.source or ROOT / "proprietary/ota-source.json").read_text())
    custom = args.source is not None
    pairs = [(Path(a.split("=", 1)[0]), Path(a.split("=", 1)[1])) for a in args.list] or default_lists()
    lists = [(lst, out, read_list(lst)) for lst, out in pairs]
    fw_pairs = [(Path(a.split("=", 1)[0]), Path(a.split("=", 1)[1])) for a in args.firmware] \
        or ([] if custom else default_firmware())
    fw_lists = [(lst, out, read_firmware(lst, source)) for lst, out in fw_pairs]
    k_pairs = [(Path(a.split("=", 1)[0]), Path(a.split("=", 1)[1])) for a in args.kernel] \
        or ([] if custom else default_kernel())
    # The pinned images go next to the kernel directory, which stock_kernel.py rewrites.
    k_lists = [(lst, out.parent / f"{out.name}-images", read_firmware(lst, source, "kernel"), out)
               for lst, out in k_pairs]

    with tempfile.TemporaryDirectory(dir=args.work) as tmp:
        work = Path(tmp)
        needed = sorted({e.origin.split("/", 1)[0] for _, _, entries in lists for e in entries})
        trees, from_ota = {}, []
        for name in needed:
            if getattr(args, f"{name}_dir"):
                trees[name] = partition_root(name, getattr(args, f"{name}_dir"))
            elif getattr(args, f"{name}_image"):
                trees[name] = partition_root(name, tree_from_image(getattr(args, f"{name}_image"), work, name))
            else:
                from_ota.append(name)
        if from_ota:
            trees.update(trees_from_ota(args.ota, source, work, args.jobs, from_ota, args.cache))

        problems = []
        fixups = {str(lst.name): {} for lst, _, _ in lists}
        for lst, out, entries in lists:
            for entry in entries:
                partition, rel = entry.origin.split("/", 1)
                src_file = trees[partition] / rel
                if not src_file.is_file():
                    problems.append(f"missing: {entry.origin}")
                    continue
                actual = sha256(src_file)
                if actual != entry.sha256:
                    problems.append(f"hash mismatch: {entry.origin} {actual} != {entry.sha256}")
                    continue
                if not args.verify_only:
                    target = out / "proprietary" / entry.path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(src_file, target)
                    renamed = rename_ndk_platform(target)
                    applied = apply_fixups(entry.path, target)
                    if renamed or applied:
                        record = {"sha256": sha256(target)}
                        if renamed:
                            record["needed_renamed"] = renamed
                        if applied:
                            record["fixups"] = applied
                        fixups[str(lst.name)][entry.path] = record
            print(f"{lst}: {len(entries)} files checked")
        problems += firmware(args.ota, source, fw_lists, args.images_dir, args.verify_only, args.jobs,
                             rollback=True)
        problems += firmware(args.ota, source, [k[:3] for k in k_lists], args.images_dir, args.verify_only,
                             args.jobs)
        if not problems and not args.verify_only:
            from stock_kernel import extract as extract_kernel  # noqa: E402
            for lst, images, entries, out in k_lists:
                info = extract_kernel(images, out)
                info["images"] = {name: digest for name, digest in entries}
                (out / "provenance.json").write_text(json.dumps(info, indent=2) + "\n")
                print(f"{lst}: kernel {info['kernel_release']}, {info['vendor_ramdisk_modules']} vendor_boot "
                      f"and {info['vendor_dlkm_modules']} vendor_dlkm modules, partial update in "
                      f"{info['partial_update_timings']} panel timings")
        if problems:
            print("[FAIL] proprietary files do not match the pinned OTA:")
            for line in problems:
                print("  " + line)
            return 1
        if not args.verify_only:
            for lst, out, entries in lists:
                (out / "proprietary/provenance.json").write_text(json.dumps({
                    "list": str(lst.name), "list_sha256": sha256(lst), "files": len(entries),
                    "ota": source["ota"]["file"], "ota_post_build": source["ota"]["post_build"],
                    "partition_sha256": {n: source["partitions"][n]["sha256"] for n in needed},
                    "fixups": fixups[str(lst.name)],
                    "relocated": {e.path: e.source for e in entries if e.source},
                }, indent=2) + "\n")
        print("[PASS] every listed file matches the official OTA"
              + (" (verify only)" if args.verify_only else ""))
        return 0


if __name__ == "__main__":
    sys.exit(main())
