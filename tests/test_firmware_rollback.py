"""Anti-rollback check of the firmware flashed with the ROM (tools/firmware_rollback.py)."""
import importlib.util
from pathlib import Path
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
spec = importlib.util.spec_from_file_location("firmware_rollback", ROOT / "tools/firmware_rollback.py")
rollback = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rollback)


def signed_elf(anti_rollback, oem_major=2, qti=True, version=7):
    """A minimal ELF32 with a load segment and an MBN hash segment."""
    header_size, phnum = 52, 2
    hash_offset = 0x100
    common = struct.pack("<6I", 0, 0, 28, 0, 3, 0)

    def metadata(major, arb):
        return struct.pack("<4I", major, 0, arb, 0) + b"\0" * (224 - 16)

    qti_md = metadata(2, 0) if qti else b""
    oem_md = metadata(oem_major, anti_rollback)
    mbn = struct.pack("<10I", 0, version, 24, len(qti_md), len(oem_md), 64, 0, 0, 104, 0)
    segment = mbn + common + qti_md + oem_md
    ident = b"\x7fELF" + bytes([1, 1, 1]) + b"\0" * 9
    ehdr = ident + struct.pack("<HHIIIIIHHHHHH", 2, 40, 1, 0, header_size, 0, 0, header_size, 32,
                               phnum, 0, 0, 0)
    load = struct.pack("<8I", 1, 0x200 + len(segment), 0, 0, 16, 16, 0x7, 0)
    hashseg = struct.pack("<8I", 0, hash_offset, 0, 0, len(segment), len(segment), 0x02200000, 0)
    image = bytearray(ehdr + load + hashseg)
    image += b"\0" * (hash_offset - len(image)) + segment
    return bytes(image)


class FirmwareRollbackTest(unittest.TestCase):
    def check(self, data):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fw.img"
            path.write_bytes(data)
            return rollback.check(path)

    def test_expected_version_is_the_official_one(self):
        self.assertEqual(rollback.EXPECTED_ANTI_ROLLBACK, 1)

    def test_official_version_passes(self):
        self.assertEqual(rollback.signed_segments(signed_elf(1))[0][2], [0, 1])
        self.assertEqual(self.check(signed_elf(1)), [])
        self.assertEqual(self.check(signed_elf(1, qti=False)), [])

    def test_higher_version_stops(self):
        self.assertIn("anti-rollback version 2", self.check(signed_elf(2))[0])

    def test_lower_version_of_a_boot_chain_image_stops(self):
        self.assertIn("anti-rollback version 0", self.check(signed_elf(0))[0])

    def test_unknown_metadata_stops(self):
        self.assertIn("unknown version", self.check(signed_elf(1, oem_major=3))[0])

    def test_unsigned_elf_stops(self):
        self.assertIn("no signed segment", self.check(signed_elf(1, version=6))[0])

    def test_signed_files_inside_a_filesystem_image(self):
        # The modem image holds signed subsystem files; some carry version 0.
        blob = b"FAT" + b"\0" * 509 + signed_elf(1) + b"\0" * 77 + signed_elf(0) + b"\0" * 64
        self.assertEqual(len(rollback.signed_segments(blob)), 2)
        self.assertEqual(self.check(blob), [])
        self.assertIn("anti-rollback version 2", self.check(blob + signed_elf(2))[0])

    def test_extraction_runs_the_check_on_firmware_only(self):
        source = (ROOT / "tools/extract_proprietary.py").read_text()
        self.assertIn("rollback=True", source)
        self.assertEqual(source.count("rollback=True"), 1)


if __name__ == "__main__":
    unittest.main()
