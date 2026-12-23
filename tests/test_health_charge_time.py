"""The health HAL reports the time to full in seconds.

The stock charger driver reports battery/time_to_full_now in other units than
the seconds Android reads it in (65535 with no estimate, on battery, in a
bugreport of 22.12). While charging fast Settings showed "1 min to full" at
21 % and "0 min" at 38 %, which no current fills. health/charge_time.h tells
the unit from the charge left and the current, and main.cpp applies it to every
report once the charge counter and the current are put right. The logic is
built and run here with the host C++ compiler when there is one.
"""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEALTH = ROOT / "health"

DRIVER = r"""
#include "charge_time.h"
#include <cstdio>
using pe::health::TimeToFull;
int main() {
    const int full = 3243000;                    /* charge_full of the bugreport */

    TimeToFull minutes;                          /* 21 %, 3 A in: at least 51 min */
    if (minutes.Seconds(75, true, 21, 3000000, 681030, full) != -1) return 2;
    if (minutes.Seconds(75, true, 21, 3000000, 681030, full) != -1) return 3;
    if (minutes.Seconds(75, true, 21, 3000000, 681030, full) != 4500) return 4;
    if (minutes.unit().value_or(0) != 60) return 5;
    if (minutes.Seconds(40, true, 38, 300000, 1232340, full) != 2400) return 6;  /* kept */
    if (minutes.Seconds(65535, true, 38, 3000000, 1232340, full) != -1) return 7;
    if (minutes.Seconds(0, true, 99, 200000, 3210000, full) != -1) return 8;
    if (minutes.Seconds(40, false, 38, -400000, 1232340, full) != -1) return 9;
    if (minutes.Seconds(2000, true, 38, 3000000, 1232340, full) != -1) return 10;  /* > a day */

    TimeToFull seconds;                          /* 50 %, 2 A in: at least 49 min */
    for (int i = 0; i < 2; i++)
        if (seconds.Seconds(4000, true, 50, 2000000, 1621500, full) != -1) return 11;
    if (seconds.Seconds(4000, true, 50, 2000000, 1621500, full) != 4000) return 12;
    if (seconds.unit().value_or(0) != 1) return 13;

    TimeToFull garbage;                          /* neither reading fits */
    for (int i = 0; i < 10; i++)
        if (garbage.Seconds(10, true, 50, 2000000, 1621500, full) != -1) return 14;
    if (garbage.unit()) return 15;

    TimeToFull slow;                             /* too little current to tell */
    for (int i = 0; i < 10; i++)
        if (slow.Seconds(75, true, 21, 100000, 681030, full) != -1) return 16;
    if (slow.unit()) return 17;

    TimeToFull edges;                            /* nearly full, no counter, no full charge */
    for (int i = 0; i < 5; i++) {
        if (edges.Seconds(10, true, 97, 1000000, 3150000, full) != -1) return 18;
        if (edges.Seconds(75, true, 21, 3000000, 0, full) != -1) return 19;
        if (edges.Seconds(75, true, 21, 3000000, 681030, 0) != -1) return 20;
        if (edges.Seconds(75, true, 21, 3000000, full, full) != -1) return 21;
    }
    if (edges.unit()) return 22;

    TimeToFull mixed;                            /* votes in a row, the same unit */
    mixed.Seconds(75, true, 21, 3000000, 681030, full);
    mixed.Seconds(75, true, 21, 3000000, 681030, full);
    mixed.Seconds(4000, true, 50, 2000000, 1621500, full);
    mixed.Seconds(75, true, 21, 3000000, 681030, full);
    if (mixed.Seconds(75, true, 21, 3000000, 681030, full) != -1) return 23;
    if (mixed.Seconds(75, true, 21, 3000000, 681030, full) != 4500) return 24;
    std::puts("ok");
    return 0;
}
"""


class ChargeTimeTest(unittest.TestCase):
    def test_unit_of_the_time_to_full(self):
        compiler = shutil.which("c++") or shutil.which("clang++") or shutil.which("g++")
        if compiler is None:
            self.skipTest("no host C++ compiler")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "driver.cpp"
            exe = Path(tmp) / "driver"
            src.write_text(DRIVER, encoding="utf-8")
            build = subprocess.run(
                [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", f"-I{HEALTH}",
                 str(src), "-o", str(exe)],
                capture_output=True, text=True, timeout=120, check=False)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30,
                                 check=False)
            self.assertEqual((run.returncode, run.stdout.strip()), (0, "ok"))

    def test_hal_applies_it_after_the_charge_counter_and_the_current(self):
        main = (HEALTH / "main.cpp").read_text(encoding="utf-8")
        self.assertIn('#include "charge_time.h"', main)
        self.assertRegex(main, r"pe::health::TimeToFull time_to_full_;")
        normalize = re.search(
            r"QtiHealth::NormalizeBatteryUnits\(HealthInfo\* health_info\)\n\{(.*?)\n\}",
            main, re.S)
        self.assertIsNotNone(normalize)
        body = normalize.group(1)
        self.assertIn("lock_guard<std::mutex> lock(units_lock_)", body)
        ttf = body.index("batteryChargeTimeToFullNowSeconds = time_to_full_.Seconds(")
        self.assertLess(body.index("batteryChargeCounterUah = charge_counter_.Uah("), ttf)
        self.assertLess(body.index("batteryCurrentMicroamps = current_sign_.Learn("), ttf)


if __name__ == "__main__":
    unittest.main()
