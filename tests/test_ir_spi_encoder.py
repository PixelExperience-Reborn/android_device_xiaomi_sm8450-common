"""The consumer IR HAL sends the bit stream of the stock HAL.

ir/ir_spi_encoder.h turns an IR pattern into the SPI bit stream of Xiaomi's
ir-spi driver. STOCK below is the algorithm of the transmit function of the
stock consumerir.qcom.so (OS3.0.8.0 vendor, read from its arm64 code: edges
5 us early, bit times b * 1000 / 1920 us, a linear search for the entry of
each bit, carrier periods of (1920000 + f / 2) / f bits with 10/25 of them on,
32-bit words from bit 31 down, the length rounded up to 1024 bytes, int32
arithmetic). The header is built and run with the host C++ compiler when
there is one, and its words are compared with STOCK.
"""
import bisect
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IR = ROOT / "ir"

DRIVER = r"""
#include "ir_spi_encoder.h"
#include <cstdio>
#include <iostream>
int main() {
    int carrier, count;
    while (std::cin >> carrier >> count) {
        std::vector<int32_t> pattern(count);
        for (auto& entry : pattern) std::cin >> entry;
        const pe::ir::Transfer t = pe::ir::Encode(carrier, pattern);
        std::printf("%d %zu", static_cast<int>(t.status), t.words.size());
        for (uint32_t w : t.words) std::printf(" %08x", w);
        std::printf("\n");
    }
    return 0;
}
"""

OK, UNSUPPORTED, BAD = 0, 1, 2


def stock(carrier, pattern):
    """Words of the stock transmit function, or None where it refuses the pattern."""
    if carrier < 1 or not pattern:
        return None
    edges, total = [], -5
    for entry in pattern:
        total += entry
        edges.append(total)
    if total >= 0x111112:
        return None
    bits = int(total * 1920 / 1000)
    if bits <= 0:
        return None
    length = bits // 8 + (1 if bits & 7 else 0)
    if length & 0x3ff:
        length = (length & ~0x3ff) + 0x400
    words = [0] * (length // 4)
    period = (1920000 + carrier // 2) // carrier
    on_bits = period * 10 // 25
    phase, word, shift = 0, 0, 31
    for b in range(bits):
        t = b * 1000 // 1920
        entry = bisect.bisect_left(edges, t)  # the first edge at or after t
        if entry % 2:
            phase, bit = 0, 0
        else:
            old, phase = phase, phase + 1
            bit = 1 if old < on_bits else 0
            if not bit and phase == period:
                phase = 0
        if bit:
            words[word] |= 1 << shift
        shift -= 1
        if shift < 0:
            shift, word = 31, word + 1
    return words


def nec(address, command):
    """An NEC frame: 9 ms mark, 4.5 ms space, 32 bits LSB first, a stop mark."""
    pattern = [9000, 4500]
    for byte in (address, address ^ 0xFF, command, command ^ 0xFF):
        for i in range(8):
            pattern += [560, 1690 if byte >> i & 1 else 560]
    return pattern + [560]


CASES = [
    (38000, nec(0x04, 0x08)),
    (38000, nec(0xA5, 0x5A) + [40000] + nec(0xA5, 0x5A)),
    (36000, [889, 889, 1778, 889, 889, 1778, 889, 889, 889]),  # RC-5 like, odd count
    (56000, [2400, 600, 1200, 600, 600, 600]),
    (30000, [1000] * 16),  # the VTS pattern at both ends of the ranges
    (56000, [1000] * 16),
    (40000, [3, 100, 50, 7]),  # first entry inside the 5 us lead
    (33000, [1, 1, 1, 1, 1, 1, 1]),
    (455000, [500, 500, 500]),
    (768000, [100, 100, 100]),  # 3 bits a period, the shortest taken
    (38000, [1118486]),  # the longest pattern the stock HAL takes
]


@unittest.skipUnless(shutil.which("g++") or shutil.which("clang++"), "no host C++ compiler")
class IrSpiEncoderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        src = Path(cls.tmp.name) / "driver.cpp"
        src.write_text(DRIVER)
        cls.exe = Path(cls.tmp.name) / "driver"
        cxx = shutil.which("g++") or shutil.which("clang++")
        subprocess.run([cxx, "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", f"-I{IR}", str(src),
                        "-o", str(cls.exe)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def encode(self, cases):
        text = "".join(f"{c} {len(p)} {' '.join(map(str, p))}\n" for c, p in cases)
        out = subprocess.run([str(self.exe)], input=text, capture_output=True, text=True, check=True).stdout
        result = []
        for line in out.splitlines():
            status, count, *words = line.split()
            self.assertEqual(int(count), len(words))
            result.append((int(status), [int(w, 16) for w in words]))
        return result

    def test_bit_for_bit_the_stock_stream(self):
        for (carrier, pattern), (status, words) in zip(CASES, self.encode(CASES)):
            with self.subTest(carrier=carrier, entries=len(pattern)):
                self.assertEqual(status, OK)
                self.assertEqual(words, stock(carrier, pattern))
                self.assertEqual(len(words) * 4 % 1024, 0)

    def test_carrier_and_duty(self):
        (status, words), = self.encode([(38000, [10000])])
        self.assertEqual(status, OK)
        stream = "".join(f"{w:032b}" for w in words)
        # 51 bits a period (37.6 kHz): 20 on, 31 off, from the first bit.
        self.assertEqual(stream[:102], ("1" * 20 + "0" * 31) * 2)
        bits = 9995 * 1920 // 1000  # 9995 us after the 5 us lead, 1.92 bits a microsecond
        pulses = [m.span() for m in re.finditer("1+", stream)]
        self.assertEqual(len(pulses), (bits + 50) // 51)
        self.assertTrue(all(start == i * 51 and end - start == 20 for i, (start, end) in enumerate(pulses[:-1])))
        # The mark ends inside the last period; the rest of the transfer is off.
        self.assertEqual(pulses[-1], (pulses[-1][0], min(pulses[-1][0] + 20, bits)))
        self.assertNotIn("1", stream[bits:])

    def test_refused(self):
        cases = [(-1, [1] * 16), (0, [1000]), (768001, [100]), (38000, []), (38000, [100, 0, 100]),
                 (38000, [100, -5]), (38000, [5]), (38000, [1118487]), (38000, [600000, 518487])]
        results = self.encode(cases)
        self.assertEqual([s for s, _ in results], [UNSUPPORTED] * 3 + [BAD] * 6)
        self.assertTrue(all(not w for _, w in results))


class IrHalWiringTest(unittest.TestCase):
    """The service, its VINTF fragment and its policy (the device ships it with the feature)."""

    def test_service(self):
        bp = (IR / "Android.bp").read_text()
        self.assertIn('name: "android.hardware.ir-service.xiaomi"', bp)
        self.assertIn('"android.hardware.ir-V1-ndk"', bp)
        self.assertIn('vintf_fragments: ["android.hardware.ir-service.xiaomi.xml"]', bp)
        rc = (IR / "android.hardware.ir-service.xiaomi.rc").read_text()
        self.assertIn("service vendor.ir-default /vendor/bin/hw/android.hardware.ir-service.xiaomi\n", rc)
        self.assertIn("    user system\n    group system\n", rc)
        main = (IR / "main.cpp").read_text()
        self.assertIn('"/dev/ir_spi"', main)
        self.assertIn("LIRC_SET_SEND_MODE == 0x40046911", main)
        self.assertIn("EX_UNSUPPORTED_OPERATION", main)  # the VTS BadFreqTest
        fragment = (IR / "android.hardware.ir-service.xiaomi.xml").read_text()
        self.assertIn("<name>android.hardware.ir</name>", fragment)
        self.assertIn("<version>1</version>", fragment)
        self.assertIn("<fqname>IConsumerIr/default</fqname>", fragment)

    def test_device_node_and_policy(self):
        rc = (ROOT / "rootdir/etc/init.target.rc").read_text()
        self.assertIn("    chmod 0660 /dev/ir_spi\n    chown system system /dev/ir_spi\n", rc)
        fc = (ROOT / "sepolicy/source/file_contexts").read_text()
        self.assertRegex(fc, r"(?m)^/dev/ir_spi\s+u:object_r:ir_spi_device:s0$")
        self.assertRegex(fc, r"(?m)^/\(vendor\|system/vendor\)/bin/hw/android\\\.hardware\\\.ir-service\\\.xiaomi"
                             r"\s+u:object_r:hal_ir_default_exec:s0$")
        self.assertRegex((ROOT / "sepolicy/vendor/device.te").read_text(), r"(?m)^type ir_spi_device, dev_type;$")
        self.assertIn("allow hal_ir_default ir_spi_device:chr_file { ioctl read write open };",
                      (ROOT / "sepolicy/vendor/hal_ir_default.te").read_text())


if __name__ == "__main__":
    unittest.main()
