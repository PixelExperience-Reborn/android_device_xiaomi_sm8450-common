"""The health HAL reports the charge counter in uAh and the current with Android's sign.

The stock charger driver reports battery/charge_counter in mAh (1616 at level 63
with charge_full 2644000 uAh in a system_server heap dump of 15.12) and
battery/current_now positive while the phone discharges with no charger
(+424000 uA in the same dump); readings on the phone confirm both (754 at
level 30, -403000 uA on a charger, +375000 uA without). health/battery_units.h puts both right and
main.cpp applies it to every report and to the single property reads. The
logic is built and run here with the host C++ compiler when there is one.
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
#include "battery_units.h"
#include <climits>
#include <cstdio>
using pe::health::ChargeCounter;
using pe::health::CurrentSign;
int main() {
    const int full = 2644000;
    ChargeCounter c;
    if (c.Uah(1616, 63, full) != 1616000) return 2;     /* the heap dump */
    if (c.Uah(40, 1, full) != 40000) return 3;          /* learned, kept near empty */
    if (c.Uah(0, 0, full) != 0) return 4;
    if (c.Uah(1616, 63, 0) != 1616000) return 5;        /* no full charge: learned */

    ChargeCounter uah;                                  /* a driver in uAh */
    if (uah.Uah(1665000, 63, full) != 1665000) return 6;
    if (uah.Uah(30000, 1, full) != 30000) return 7;

    ChargeCounter fresh;
    if (fresh.Uah(20, 1, full) != 20000) return 8;      /* decided on its own */
    if (fresh.Uah(1616, 63, 0) != 1616) return 9;       /* nothing to decide on */

    ChargeCounter big;
    if (big.Uah(1616, 63, full) != 1616000) return 10;
    if (big.Uah(3000000, 1, full) != 3000000) return 11;  /* would overflow */

    CurrentSign s;                                      /* the stock driver */
    if (s.Learn(424000, false, false) != -424000) return 12;  /* the heap dump */
    if (s.Learn(-2000000, true, true) != 2000000) return 13;
    if (s.Learn(500000, true, true) != -500000) return 14;    /* charger, net out */
    if (s.Learn(0, false, false) != 0) return 15;
    if (s.Apply(-2000000) != 2000000) return 16;
    if (s.Apply(INT_MIN) != INT_MIN) return 17;

    /* Termux readings of 15.12 at level 30: charge_counter 754 on a charger and
     * 757 without; current_now -403000 charging, +375000 discharging. */
    ChargeCounter phone;
    if (phone.Uah(754, 30, full) != 754000) return 24;
    CurrentSign phone_sign;
    if (phone_sign.Learn(375000, false, false) != -375000) return 25;
    if (phone_sign.Learn(-403000, true, true) != 403000) return 26;
    CurrentSign phone_on_charger;
    if (phone_on_charger.Learn(-160000, true, true) != 160000) return 27;
    if (phone_on_charger.Learn(163000, false, false) != -163000) return 28;

    CurrentSign android_sign;                           /* a driver with Android's sign */
    if (android_sign.Learn(-424000, false, false) != -424000) return 18;
    if (android_sign.Learn(1500000, true, true) != 1500000) return 19;

    CurrentSign on_charger;                             /* booted on a charger */
    if (on_charger.Apply(-1500000) != -1500000) return 20;
    if (on_charger.Learn(-1500000, true, true) != 1500000) return 21;
    if (on_charger.Learn(300000, false, false) != -300000) return 22;
    if (on_charger.Learn(-1200000, true, true) != 1200000) return 23;
    std::puts("ok");
    return 0;
}
"""


class BatteryUnitsTest(unittest.TestCase):
    def test_units_and_sign_on_the_values_of_the_heap_dump(self):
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

    def test_hal_applies_it_to_reports_and_property_reads(self):
        main = (HEALTH / "main.cpp").read_text(encoding="utf-8")
        self.assertIn('#include "battery_units.h"', main)
        for method in ("getChargeCounterUah", "getCurrentNowMicroamps",
                       "getCurrentAverageMicroamps"):
            self.assertRegex(main, rf"ndk::ScopedAStatus {method}\(int32_t\* out\) override;")
            self.assertRegex(main, rf"QtiHealth::{method}\(\s*int32_t\* out\)")
        update = re.search(r"QtiHealth::UpdateHealthInfo\(HealthInfo\* health_info\)\n\{(.*?)\n\}",
                           main, re.S)
        self.assertIsNotNone(update)
        body = update.group(1)
        # The sign is learned from the final charger fields of the report.
        self.assertLess(body.index("RideOutChargerDrop"), body.index("NormalizeBatteryUnits"))
        self.assertLess(body.index("ReportUntypedUsbCharger"), body.index("NormalizeBatteryUnits"))


if __name__ == "__main__":
    unittest.main()
