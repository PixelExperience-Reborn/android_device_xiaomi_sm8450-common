"""Anti-rollback versions of the signed firmware images flashed with the ROM.

The boot chain of SM8475 (PBL, then XBL, then TZ, hypervisor, ABL, ...)
refuses an image whose anti-rollback version is lower than the one fused in
the SoC, and booting an image with a higher version raises the fuse for good.
Flashing firmware below the fuse leaves the phone in EDL (9008), which only an
authorized Xiaomi account can flash. Flashing firmware above every official
release would raise the fuse so that no official firmware boots any more.

The version sits in the signing metadata of the hash segment of each signed
ELF (MBN header version 7: the QTI and the OEM metadata, version 2.0, carry
anti_rollback_version as their third word). Every signed image of mondrian's
official firmware has version 1: all images of OS3.0.8.0.VMNCNXM (China, the
firmware of firmware-files.txt) and of OS3.0.5.0.VMNMIXM (Global), checked
from the official OTA payloads. A change of the pinned firmware that carries
another version stops the extraction until a maintainer has looked at it.

Raw images are scanned for ELF headers at any offset: XBL holds two signed
ELFs after its loader, and the modem, dsp and bluetooth filesystem images
hold the signed .mdt files of the subsystems. An image that is itself an ELF
must yield at least one signed segment.
"""

from __future__ import annotations

from pathlib import Path
import struct
import sys

# Anti-rollback version of every official mondrian firmware (see above).
EXPECTED_ANTI_ROLLBACK = 1

_ELF = b"\x7fELF"
_HASH_SEGMENT = 2  # bits 24-26 of p_flags: the hash segment of a signed image
_HEADER_V7 = struct.Struct("<10I")  # reserved, version, common, qti, oem metadata sizes, ...
_COMMON_SIZE = 24
_METADATA_SIZE = 224


def _program_headers(data: bytes, base: int):
    """(p_flags, p_offset) of the ELF at `base`; nothing if it is not a sane ELF."""
    ident = data[base:base + 6]
    if len(ident) < 6 or ident[4] not in (1, 2) or ident[5] != 1:
        return
    try:
        if ident[4] == 2:
            phoff, = struct.unpack_from("<Q", data, base + 0x20)
            phentsize, phnum = struct.unpack_from("<HH", data, base + 0x36)
        else:
            phoff, = struct.unpack_from("<I", data, base + 0x1C)
            phentsize, phnum = struct.unpack_from("<HH", data, base + 0x2A)
        if phentsize not in (32, 56) or not 0 < phnum < 512:
            return
        for index in range(phnum):
            at = base + phoff + index * phentsize
            if phentsize == 56:
                _, flags, offset = struct.unpack_from("<IIQ", data, at)
            else:
                _, offset, _, _, _, _, flags = struct.unpack_from("<7I", data, at)
            yield flags, offset
    except struct.error:
        return


def signed_segments(data: bytes) -> list[tuple[int, int, list[int]]]:
    """(ELF offset, software id, anti-rollback versions) of each MBN v7 signed ELF in `data`."""
    found = []
    base = data.find(_ELF)
    while base != -1:
        for flags, offset in _program_headers(data, base):
            if (flags >> 24) & 7 != _HASH_SEGMENT:
                continue
            at = base + offset
            if at + _HEADER_V7.size + _COMMON_SIZE > len(data):
                continue
            header = _HEADER_V7.unpack_from(data, at)
            version, common, qti, oem = header[1:5]
            if version != 7 or common != _COMMON_SIZE or qti not in (0, _METADATA_SIZE) \
                    or oem not in (0, _METADATA_SIZE) or not (qti or oem):
                continue
            meta = at + _HEADER_V7.size
            software_id = struct.unpack_from("<6I", data, meta)[2]
            versions = []
            for size, start in ((qti, meta + common), (oem, meta + common + qti)):
                if size:
                    major, _minor, anti_rollback = struct.unpack_from("<3I", data, start)
                    versions.append(anti_rollback if major == 2 else -1)
            found.append((base, software_id, versions))
        base = data.find(_ELF, base + 1)
    return found


def check(path: Path, expected: int = EXPECTED_ANTI_ROLLBACK) -> list[str]:
    """Problems of one firmware image: a version other than `expected`, or unreadable signing data."""
    data = path.read_bytes()
    segments = signed_segments(data)
    problems = []
    if data.startswith(_ELF) and not segments:
        problems.append(f"{path.name}: no signed segment could be read")
    for base, software_id, versions in segments:
        if -1 in versions:
            problems.append(f"{path.name}: ELF at {base} (sw_id {software_id}): "
                            "signing metadata of an unknown version")
        # The modem holds a few subsystem images signed with version 0: below
        # the fuse they only fail to load, they cannot stop the boot chain.
        elif max(versions) > expected or (data.startswith(_ELF) and max(versions) != expected):
            problems.append(f"{path.name}: ELF at {base} (sw_id {software_id}): "
                            f"anti-rollback version {max(versions)}, expected {expected}")
    return problems


def main(argv: list[str]) -> int:
    problems = []
    for name in argv:
        path = Path(name)
        found = signed_segments(path.read_bytes())
        print(f"{path.name}: {len(found)} signed ELF(s), versions "
              f"{sorted({max(v) for _, _, v in found})}")
        problems += check(path)
    for line in problems:
        print(f"[FAIL] {line}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
