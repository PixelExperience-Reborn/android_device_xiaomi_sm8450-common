"""Contract for the SM8475 proprietary file list, its OTA provenance and the extraction tools."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LIST = ROOT / "proprietary-files.txt"
SOURCE = json.loads((ROOT / "proprietary/ota-source.json").read_text())


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


extract = load("extract_proprietary")
payload = load("ota_payload")

# Services, engines and platform files that are deliberately not taken from the OTA.
FORBIDDEN = [
    # The HyperOS camera app, its HAL extension and engine are mondrian's (its list).
    r"libmialgoengine\.so$", r"/com\.xiaomi\.plugin\.", r"campostproc", r"/camera\.xiaomi\.so$", r"MiuiCamera",
    # DPM: the system_ext dpmd/tcmd daemons (persist.vendor.dpm.feature) and their libraries;
    # this build runs the vendor DPM (vendor.dpmd, dpmQmiMgr).
    r"^system_ext/bin/", r"^system_ext/(etc/dpm|lib64/[^/]*dpm)", r"soter", r"mlipay", r"trustedui",
    r"tui_comm", r"wfd", r"vppservice|/libvpp|/rfsa/adsp/libVpp", r"dolby", r"/bin/hw/vendor\.xiaomi\.",
    r"vendor\.qti\.hardware\.factory", r"diag-router|diag_mdlog", r"ATFWD", r"qvr", r"sxr",
    r"^vendor/etc/vintf/", r"/init\.(qcom|target)\.rc$",
]
# Built by AOSP 17 for the vendor partition; a stock copy would conflict with it.
# The Qualcomm HALs (display composer, AudioReach PAL/AGM, IPACM) come from stock
# for the first stable build: their source repositories (hardware/qcom-caf,
# vendor/qcom/opensource) are not in the build manifest yet (docs/A17_HAL_MATRIX.md).
SOURCE_BUILT = {
    # AOSP libraries Xiaomi copied into vendor; AOSP 17 builds their vendor variants.
    "libcodec2_vndk.so", "libcodec2_hidl@1.0.so", "libcodec2_hidl_plugin.so", "libstagefright_bufferpool@2.0.1.so",
    "libavservices_minijail.so", "android.system.net.netd@1.0.so", "android.system.net.netd@1.1.so",
    "libhidltransport.so", "libmemunreachable.so", "android.frameworks.sensorservice@1.0.so",
    "libhwbinder.so", "libdrm.so", "libnetfilter_conntrack.so", "libnfnetlink.so",
    # The stock KeyMint (libqtikeymint, libkeymasterprovision) and the NFC/eSE
    # clients (jcos/ls/se_nq) link these; a stock copy installed at the same
    # vendor path as the AOSP 17 vendor variant is a duplicate install. The
    # classes KeyMint uses (AuthorizationSet, GenerateCsrRequest/Response,
    # GenerateRkpKeyResponse, KeymasterResponse, Serializable) have the same
    # members and virtuals in Android 12 (the stock vendor) and 17.
    "libkeymaster_messages.so", "libchrome.so",
    # Boot control is the Qualcomm AIDL HAL built from hardware/qcom-caf/bootctrl
    # (vendor and recovery), with libboot_control_qti and gpt-utils from
    # source: none of the stock HIDL chain ships.
    "android.hardware.boot@1.2-service", "android.hardware.boot@1.2-service.rc",
    "android.hardware.boot@1.0-impl-1.2-qti.so", "libboot_control_qti.so", "librecovery_updater.so",
    # The stock sensors multihal service is the AOSP default HalProxy with
    # hals.conf; Android 17 builds it with its rc and VINTF fragment, the
    # sub-HALs (sensors.ssc and others) stay stock.
    "android.hardware.sensors@2.1-service.multihal", "android.hardware.sensors@2.1-service-multihal.rc",
    # AOSP 17 HAL service wrappers and modules
    "audio.r_submix.default.so", "audio.usb.default.so", "audio.bluetooth.default.so",
    # The HIDL Bluetooth audio session of the stock btaudio_offload_if (PAL A2DP
    # offload): the Android 17 one forwards it to the AIDL provider, the stock
    # copy knows only the HIDL providers Android 17 does not accept at level 7.
    # Its exports (BluetoothAudioSession, BluetoothAudioSessionInstance,
    # PortStatusCallbacks with two callbacks) are the same in both.
    "libbluetooth_audio_session.so",
}


# PRODUCT_COPY_FILES keeps the first copy to a destination and drops the rest
# (build/make/core/Makefile, product_copy_files_ignored.txt), and the entries of
# an inherited makefile come where inherit-product is called: the vendor
# makefile of this list, inherited at the top, would win over the tree's own
# file of the same destination.
_OUT = {"$(TARGET_COPY_OUT_VENDOR)": "vendor", "$(TARGET_COPY_OUT_ODM)": "odm",
        "$(TARGET_COPY_OUT_PRODUCT)": "product", "$(TARGET_COPY_OUT_SYSTEM_EXT)": "system_ext",
        "$(TARGET_COPY_OUT_SYSTEM)": "system"}


def copy_destinations(makefile):
    text = makefile.read_text().replace("\\\n", " ")
    found = set()
    for match in re.finditer(r"^\s*PRODUCT_COPY_FILES\s*[+:]?=(.*)$", text, re.M):
        for word in match.group(1).split():
            if word.startswith("#"):
                break
            if ":" in word:
                destination = word.split(":")[1]
                for macro, partition in _OUT.items():
                    destination = destination.replace(macro, partition)
                found.add(destination)
    return found


class ProprietaryList(unittest.TestCase):
    entries = extract.read_list(LIST)

    def test_entries_are_sectioned_unique_and_sorted(self):
        self.assertGreater(len(self.entries), 300)
        sections = {}
        for entry in self.entries:
            sections.setdefault(entry.section, []).append(entry.path)
        for section, paths in sections.items():
            with self.subTest(section=section):
                self.assertEqual(paths, sorted(paths))
        text = LIST.read_text()
        for header in re.findall(r"^# === (.+) ===$", text, re.M):
            following = text.split(f"# === {header} ===", 1)[1].lstrip("\n").splitlines()[0]
            self.assertTrue(following.startswith("# "), f"section {header} lacks a reason line")

    def test_nothing_excluded_or_built_from_source_is_listed(self):
        for entry in self.entries:
            with self.subTest(path=entry.path):
                for pattern in FORBIDDEN:
                    self.assertIsNone(re.search(pattern, entry.path), pattern)
                self.assertNotIn(Path(entry.path).name, SOURCE_BUILT)

    def test_files_of_the_tree_are_not_listed(self):
        tree = copy_destinations(ROOT / "common.mk")
        self.assertIn("vendor/etc/snapdragon_color_libs_config.xml", tree)
        self.assertEqual(sorted(tree & {entry.path for entry in self.entries}), [])

    def test_header_names_the_pinned_ota(self):
        head = LIST.read_text().split("# ===", 1)[0]
        fingerprint, _, version = SOURCE["ota"]["post_build"].split(":user")[0].rpartition("/")
        self.assertIn(fingerprint, head)
        self.assertIn(version, head)
        self.assertIn("not redistributed", head)

    def test_gpu_firmware_matches_kernel_requests(self):
        paths = {e.path for e in self.entries}
        for name in ("a730_sqe.fw", "gmu_gen70000.bin", "a730_zap.mdt", "vpu20_4v.mdt", "evass.mdt"):
            self.assertIn("vendor/firmware/" + name, paths)


class OtaSource(unittest.TestCase):
    def test_pinned_provenance(self):
        ota, vendor = SOURCE["ota"], SOURCE["partitions"]["vendor"]
        self.assertTrue(all(u.startswith("https://") and u.endswith(ota["file"]) for u in ota["urls"]))
        self.assertGreaterEqual(len(ota["urls"]), 2)
        self.assertRegex(ota["payload_metadata"]["sha256"], r"^[0-9a-f]{64}$")
        self.assertRegex(vendor["sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(vendor["board_api_level"], 31)
        for name, part in SOURCE["partitions"].items():
            self.assertRegex(part["sha256"], r"^[0-9a-f]{64}$", name)
            if part.get("type") == "firmware":
                # Raw firmware images of the payload (mondrian's firmware-files.txt).
                self.assertGreater(part["size"], 0, name)
                self.assertNotIn(name, ("boot", "vendor_boot", "dtbo", "recovery", "vbmeta"), name)
            elif part.get("type") == "kernel":
                # The stock kernel images (mondrian's kernel-files.txt, tools/stock_kernel.py).
                self.assertIn(name, ("boot", "vendor_boot", "dtbo", "vendor_dlkm"), name)
                self.assertGreater(part["size"], 0, name)
            else:
                self.assertEqual(part["filesystem"], "erofs", name)
        self.assertIn("OS3.0.8.0.VMNCNXM", ota["post_build"])
        self.assertIn("mondrian", vendor["build_fingerprint"])


class Tools(unittest.TestCase):
    def test_firmware_is_copied_only_when_pinned_and_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            image = tmp / "images/abl.img"
            image.parent.mkdir()
            image.write_bytes(b"abl firmware")
            digest = hashlib.sha256(b"abl firmware").hexdigest()
            source = {"partitions": {"abl": {"size": 12, "sha256": digest, "type": "firmware"}}}
            lst = tmp / "firmware-files.txt"
            lst.write_text(f"# firmware\nabl|{digest}\n")
            entries = extract.read_firmware(lst, source)
            self.assertEqual(entries, [("abl", digest)])
            out = tmp / "radio"
            self.assertEqual(extract.firmware(None, source, [(lst, out, entries)], tmp / "images", False, 1), [])
            self.assertEqual((out / "abl.img").read_bytes(), b"abl firmware")
            image.write_bytes(b"tampered")
            (out / "abl.img").unlink()
            self.assertTrue(extract.firmware(None, source, [(lst, out, entries)], tmp / "images", False, 1))
            self.assertFalse((out / "abl.img").exists())
            lst.write_text("boot|" + digest + "\n")
            with self.assertRaises(extract.ListError):
                extract.read_firmware(lst, source)

    def test_read_list_rejects_malformed_and_duplicate_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "list.txt"
            for body in ("vendor/a|" + "0" * 64 + "\n",                           # before a section
                         "# === S ===\n# why\nvendor/a|xyz\n",                      # bad hash
                         "# === S ===\n# why\nvendor/a|" + "0" * 64 + "\nvendor/a|" + "1" * 64 + "\n",
                         # two sources installed at one path, a destination equal to its source
                         "# === S ===\n# why\nproduct/a:system_ext/a|" + "0" * 64
                         + "\nsystem_ext/a|" + "1" * 64 + "\n",
                         "# === S ===\n# why\nproduct/a:product/a|" + "0" * 64 + "\n",
                         "# === S ===\n# why\nproduct/a:data/a|" + "0" * 64 + "\n"):
                bad.write_text(body)
                with self.assertRaises(extract.ListError):
                    extract.read_list(bad)

    def test_extract_copies_verified_files_and_rejects_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            vendor = tmp / "vendor"
            (vendor / "lib64").mkdir(parents=True)
            (vendor / "lib64/libx.so").write_bytes(b"x")
            (vendor / "etc").mkdir()
            (vendor / "etc/y.conf").write_bytes(b"y")
            digest = lambda b: hashlib.sha256(b).hexdigest()
            lst = tmp / "list.txt"
            odm = tmp / "odm"
            (odm / "lib64").mkdir(parents=True)
            (odm / "lib64/libz.so").write_bytes(b"z")
            lst.write_text(f"# === S ===\n# why\nodm/lib64/libz.so|{digest(b'z')}\n"
                           f"vendor/etc/y.conf|{digest(b'y')}\nvendor/lib64/libx.so|{digest(b'x')}\n")
            out = tmp / "out"
            cmd = [sys.executable, "-I", str(ROOT / "tools/extract_proprietary.py"),
                   "--vendor-dir", str(vendor), "--odm-dir", str(odm), "--list", f"{lst}={out}"]
            subprocess.run(cmd + ["--verify-only"], check=True, capture_output=True)
            self.assertFalse(out.exists())
            subprocess.run(cmd, check=True, capture_output=True)
            self.assertEqual((out / "proprietary/vendor/lib64/libx.so").read_bytes(), b"x")
            self.assertEqual((out / "proprietary/odm/lib64/libz.so").read_bytes(), b"z")
            self.assertEqual(json.loads((out / "proprietary/provenance.json").read_text())["files"], 3)
            (vendor / "lib64/libx.so").write_bytes(b"changed")
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("hash mismatch: vendor/lib64/libx.so", result.stdout)

    def test_another_pinned_ota(self):
        # --source pins another official OTA (mondrian miuicamera/ota-source.json): only the
        # --list lists are read, and its provenance names that OTA.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            digest = lambda b: hashlib.sha256(b).hexdigest()
            product = tmp / "product"
            (product / "priv-app/App").mkdir(parents=True)
            (product / "priv-app/App/App.apk").write_bytes(b"apk")
            source = tmp / "ota-source.json"
            source.write_text(json.dumps({
                "ota": {"file": "other-ota.zip", "size": 1, "urls": [], "post_build": "other/build",
                        "payload_metadata": {"offset": 0, "size": 0, "sha256": "0" * 64}},
                "partitions": {"product": {"size": 1, "sha256": "1" * 64, "filesystem": "erofs"}}}))
            lst = tmp / "list.txt"
            lst.write_text(f"# === App ===\nproduct/priv-app/App/App.apk|{digest(b'apk')}\n")
            out = tmp / "out"
            tool = [sys.executable, "-I", str(ROOT / "tools/extract_proprietary.py"), "--source", str(source)]
            result = subprocess.run(tool, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("--source requires --list", result.stderr)
            subprocess.run(tool + ["--product-dir", str(product), "--list", f"{lst}={out}"],
                           check=True, capture_output=True)
            self.assertEqual((out / "proprietary/product/priv-app/App/App.apk").read_bytes(), b"apk")
            provenance = json.loads((out / "proprietary/provenance.json").read_text())
            self.assertEqual((provenance["ota"], provenance["ota_post_build"]), ("other-ota.zip", "other/build"))
            self.assertEqual(provenance["partition_sha256"], {"product": "1" * 64})

    def test_system_partitions_and_system_as_root(self):
        # The IMS apps come from system_ext and product; one library from the
        # system image, whose files are under <image root>/system.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            digest = lambda b: hashlib.sha256(b).hexdigest()
            system = tmp / "system_img"
            (system / "system/lib64").mkdir(parents=True)
            (system / "system/build.prop").write_text("ro.build.type=user\n")
            (system / "system/lib64/liba.so").write_bytes(b"a")
            system_ext = tmp / "system_ext"
            (system_ext / "priv-app/ims").mkdir(parents=True)
            (system_ext / "priv-app/ims/ims.apk").write_bytes(b"apk")
            product = tmp / "product"
            (product / "framework").mkdir(parents=True)
            (product / "framework/p.jar").write_bytes(b"jar")
            lst = tmp / "list.txt"
            lst.write_text(f"# === S ===\n# why\nproduct/framework/p.jar|{digest(b'jar')}\n"
                           f"system/lib64/liba.so|{digest(b'a')}\n"
                           f"system_ext/priv-app/ims/ims.apk;REQUIRED=QtiTelephonyCompat|{digest(b'apk')}\n")
            self.assertEqual([e.path for e in extract.read_list(lst)],
                             ["product/framework/p.jar", "system/lib64/liba.so", "system_ext/priv-app/ims/ims.apk"])
            out = tmp / "out"
            subprocess.run([sys.executable, "-I", str(ROOT / "tools/extract_proprietary.py"),
                            "--system-dir", str(system), "--system_ext-dir", str(system_ext),
                            "--product-dir", str(product), "--list", f"{lst}={out}"], check=True, capture_output=True)
            self.assertEqual((out / "proprietary/system/lib64/liba.so").read_bytes(), b"a")
            self.assertEqual((out / "proprietary/system_ext/priv-app/ims/ims.apk").read_bytes(), b"apk")
            self.assertEqual((out / "proprietary/product/framework/p.jar").read_bytes(), b"jar")
            self.assertEqual(extract.partition_root("system", system), system / "system")
            self.assertEqual(extract.partition_root("vendor", system), system)

    def test_relocated_entry_is_checked_at_its_source_and_copied_to_its_destination(self):
        # The MIUI camera is a product app of the OTA that is installed in
        # system_ext, where a bundled app may load the system_ext JNI libraries.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            digest = lambda b: hashlib.sha256(b).hexdigest()
            product = tmp / "product"
            (product / "priv-app/Cam").mkdir(parents=True)
            (product / "priv-app/Cam/Cam.apk").write_bytes(b"cam")
            lst = tmp / "list.txt"
            lst.write_text("# === S ===\n# why\n"
                           f"product/priv-app/Cam/Cam.apk:system_ext/priv-app/Cam/Cam.apk;PRESIGNED|{digest(b'cam')}\n")
            [entry] = extract.read_list(lst)
            self.assertEqual((entry.path, entry.origin), ("system_ext/priv-app/Cam/Cam.apk",
                                                         "product/priv-app/Cam/Cam.apk"))
            out = tmp / "out"
            cmd = [sys.executable, "-I", str(ROOT / "tools/extract_proprietary.py"),
                   "--product-dir", str(product), "--list", f"{lst}={out}"]
            subprocess.run(cmd, check=True, capture_output=True)
            self.assertEqual((out / "proprietary/system_ext/priv-app/Cam/Cam.apk").read_bytes(), b"cam")
            self.assertFalse((out / "proprietary/product").exists())
            provenance = json.loads((out / "proprietary/provenance.json").read_text())
            self.assertEqual(provenance["relocated"],
                             {"system_ext/priv-app/Cam/Cam.apk": "product/priv-app/Cam/Cam.apk"})
            (product / "priv-app/Cam/Cam.apk").write_bytes(b"other")
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("hash mismatch: product/priv-app/Cam/Cam.apk", result.stdout)

    def test_partition_cache_holds_only_the_pinned_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            body = b"erofs image"
            digest = hashlib.sha256(body).hexdigest()
            source = {"partitions": {"product": {"size": len(body), "sha256": digest}}}
            self.assertIsNone(extract.cached_image(None, "product", source))
            self.assertIsNone(extract.cached_image(cache, "product", source))
            image = cache / f"product-{digest}.img"
            image.write_bytes(body)
            self.assertEqual(extract.cached_image(cache, "product", source), image)
            image.write_bytes(b"erofs imagE")  # same size, other content
            self.assertIsNone(extract.cached_image(cache, "product", source))

    def test_progress_is_reported_every_ten_percent(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            report = extract.progress_printer("product")
            for done in range(1, 2276):
                report(done, 2275)
        lines = out.getvalue().splitlines()
        self.assertLessEqual(len(lines), 11)
        self.assertEqual(lines[-1], "  product: 2275/2275 operations")

    def test_manifest_parser(self):
        def varint(n):
            out = b""
            while True:
                byte, n = n & 0x7F, n >> 7
                out += bytes([byte | (0x80 if n else 0)])
                if not n:
                    return out

        def field(number, value):
            if isinstance(value, int):
                return varint(number << 3) + varint(value)
            return varint(number << 3 | 2) + varint(len(value)) + value

        extent = field(1, 5) + field(2, 2)
        op = field(1, payload.REPLACE_XZ) + field(2, 100) + field(3, 30) + field(6, extent) + field(8, b"\xab" * 32)
        info = field(1, 8192) + field(2, b"\xcd" * 32)
        part = field(1, b"vendor") + field(7, info) + field(8, op)
        block, parts = payload.parse_manifest(field(3, 4096) + field(13, part))
        self.assertEqual(block, 4096)
        vendor = parts["vendor"]
        self.assertEqual((vendor["size"], vendor["hash"]), (8192, "cd" * 32))
        self.assertEqual(vendor["ops"], [{"type": payload.REPLACE_XZ, "offset": 100, "length": 30,
                                          "dst": [(5, 2)], "sha256": "ab" * 32}])


if __name__ == "__main__":
    unittest.main()
