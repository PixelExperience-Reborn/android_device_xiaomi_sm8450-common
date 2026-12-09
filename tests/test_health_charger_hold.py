"""The health HAL rides out the drop of a charger right after its plug-in.

The stock charger driver reports the usb supply online for 30-45 ms after a
plug-in, offline for about a second, then online for good; Android took that
for two plug-ins (two charging sounds and vibrations). health/charger_hold.h
keeps the charger reported through such a drop, and main.cpp applies it with a
timer in the health loop. The logic is built and run here with the host C++
compiler when there is one.
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEALTH = ROOT / "health"

# Battery history of the bugreport of 09.12 (ms): +plugged usb at 393,
# -plugged at 422, +plugged usb at 1412, then usb -> ac at 1512. A second
# connection after an unplug, then a quick unplug right after a plug-in.
DRIVER = r"""
#include "charger_hold.h"
#include <cstdio>
using pe::health::ChargerHold;
static ChargerHold::Time ms(long v) { return std::chrono::milliseconds(v); }
int main() {
    ChargerHold h;
    int plugins = 0;
    bool shown = false;
    auto read = [&](long t, bool online) {
        auto d = h.Update(ms(t), online);
        bool now = d.hold || online;
        if (now && !shown) plugins++;
        shown = now;
        return d;
    };
    read(0, false);
    read(393, true);
    auto d = read(422, false);
    if (!d.hold || d.recheck_in != ms(2000)) return 2;
    d = read(422, false);  /* the loop reads twice per uevent */
    if (!d.hold || d.recheck_in != ms(2000)) return 3;
    d = read(1412, true);
    if (d.hold || d.recheck_in) return 4;
    read(1512, true);
    if (plugins != 1 || !shown) return 5;
    d = read(60000, false);  /* unplugged long after: at once */
    if (d.hold || shown) return 6;
    read(70000, true);
    d = read(70100, false);  /* unplugged right after a plug-in */
    if (!d.hold) return 7;
    d = read(72099, false);
    if (!d.hold || d.recheck_in != ms(1)) return 8;
    d = read(72100, false);  /* the recheck at the end of the hold */
    if (d.hold || d.recheck_in || shown || h.holding()) return 9;
    if (plugins != 2) return 10;
    std::puts("ok");
    return 0;
}
"""


class ChargerHoldTest(unittest.TestCase):
    def test_hold_logic_on_the_plug_in_of_the_bugreport(self):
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

    def test_main_applies_the_hold_with_a_loop_timer(self):
        main = (HEALTH / "main.cpp").read_text()
        self.assertIn('#include "charger_hold.h"', main)
        # Read on the health loop, never from another thread: Health polls binder
        # from the loop and BatteryMonitor is not thread safe.
        self.assertIn("timerfd_create(CLOCK_BOOTTIME_ALARM", main)
        self.assertIn("RegisterEvent(recheck_fd_, recheck_event, EVENT_WAKEUP_FD)", main)
        self.assertNotIn("std::thread", main)
        for field in ("chargerAcOnline", "chargerUsbOnline", "batteryStatus", "chargingState"):
            self.assertIn(f"health_info->{field} = last_charger_.", main)
        hold = (HEALTH / "charger_hold.h").read_text()
        self.assertIn("kSettle = std::chrono::milliseconds(1500)", hold)
        self.assertIn("kHold = std::chrono::milliseconds(2000)", hold)


if __name__ == "__main__":
    unittest.main()
