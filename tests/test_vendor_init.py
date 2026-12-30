"""The vendor init of sm8450-common against what this build ships.

init.qcom.rc and init.target.rc (rootdir/etc) are the stock OS3.0.8.0 ones
kept to taro; the other scripts come unmodified from the stock vendor
through the proprietary lists. Every import must be shipped, every service
binary must be listed, and what was left out must stay out.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sibling(*names):
    """A sibling tree: next to this one (device/xiaomi/* in the source tree,
    android_device_xiaomi_* side by side) or in .ci/ (checked out by CI)."""
    for base in (ROOT.parent, ROOT / ".ci"):
        for name in names:
            if (base / name).is_dir():
                return base / name
    return None


DEVICE = sibling("mondrian", "android_device_xiaomi_mondrian") or ROOT.parent / "mondrian"
RC = ("init.qcom.rc", "init.target.rc", "init.qcom.usb.rc")
DISALLOWED = re.compile(r"dhcpcd|wigig|qti-testscripts|migt|metis|mi_log"
                        r"|miui|/dev/uhid|fmsmd|radio_iris|init\.qcom\.usb\.sh|init\.qcom\.sh")
VITAL = {"vendor.qrtr-ns", "vendor.pd_mapper", "vendor.per_mgr", "vendor.per_proxy",
         "qcom-c_main-sh", "cnss-daemon", "vendor.nv_mac", "vendor.ssr_setup"}


def listed():
    paths = set()
    for lst in (ROOT / "proprietary-files.txt", DEVICE / "proprietary-files.txt"):
        if not lst.exists():
            continue
        for line in lst.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                paths.add(line.split("|")[0].split(";")[0].lstrip("-"))
    return paths


class VendorInitTest(unittest.TestCase):
    def setUp(self):
        self.text = {name: (ROOT / "rootdir/etc" / name).read_text() for name in RC}
        self.listed = listed()
        self.common = (ROOT / "common.mk").read_text()

    def test_installed_to_vendor_init_hw(self):
        for name in RC:
            self.assertIn(f"device/xiaomi/sm8450-common/rootdir/etc/{name}:"
                          f"$(TARGET_COPY_OUT_VENDOR)/etc/init/hw/{name}", self.common)

    def test_imports_are_shipped(self):
        shipped = {f"/vendor/etc/init/hw/{n}" for n in RC}
        shipped |= {"/" + p for p in self.listed if p.startswith("vendor/etc/init/")}
        for name, text in self.text.items():
            for target in re.findall(r"(?m)^import\s+(\S+)", text):
                self.assertIn(target, shipped, f"{name} imports {target}")

    def test_service_binaries_are_listed(self):
        names = set()
        for name, text in self.text.items():
            for service, binary in re.findall(r"(?m)^service\s+(\S+)\s+(\S+)", text):
                names.add(service)
                path = binary.lstrip("/")
                self.assertIn(path, self.listed, f"{name}: {service} runs {binary}")
        self.assertLessEqual(VITAL, names)

    def test_scripts_run_by_init_are_listed(self):
        for name, text in self.text.items():
            for script in re.findall(r"/vendor/bin/([\w.\-]+\.sh)", text):
                self.assertIn(f"vendor/bin/{script}", self.listed, f"{name} runs {script}")

    def test_left_out_stays_out(self):
        for name, text in self.text.items():
            code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
            self.assertIsNone(DISALLOWED.search(code), name)

    def test_platform_ueventd_is_the_stock_one(self):
        # Device node permissions of the platform (kgsl, adsprpc, qseecom...).
        self.assertIn("vendor/etc/ueventd.rc", self.listed)

    def test_battery_authentication_is_started(self):
        # batterysecret (Xiaomi battery and charger authentication) has its rc
        # in /vendor/etc/init/hw, which init does not read by itself: stock
        # imports it from init.target.rc.
        self.assertIn("import /vendor/etc/init/hw/init.batterysecret.rc",
                      self.text["init.target.rc"].splitlines())

    def test_thermal_daemon_is_started(self):
        # mi_thermald (Xiaomi thermal daemon, with the thermal configurations
        # of the device vendor) has its rc in /vendor/etc/init/hw: stock
        # imports it from init.target.rc. It reads the nodes of the stock
        # mi_thermal_interface module; system writes the scene and the
        # temperatures, the camera the flash state.
        rc = self.text["init.target.rc"]
        self.assertIn("import /vendor/etc/init/hw/init.mi_thermald.rc", rc.splitlines())
        for node in ("thermal_message/sconfig", "thermal_message/charger_temp",
                     "thermal_message/board_sensor_temp_comp", "thermal_message/cpu_nolimit_temp",
                     "thermal_message/balance_mode", "power_save/power_level",
                     "power_save/powersave_mode"):
            self.assertIn(f"chown system system /sys/class/thermal/{node}", rc)
        self.assertIn("chown cameraserver cameraserver /sys/class/thermal/thermal_message/flash_state", rc)
        # The perf HAL writes thermal_message/boost as root: no world-writable node.
        self.assertNotRegex(rc, r"chmod\s+0666\s+/sys/class/thermal/")

    def test_thermal_scene_is_left_to_the_power_hal(self):
        # The power HAL writes the scene from the screen and battery saver:
        # 30 (thermal-per-normal.conf) with the screen on, 0 otherwise. init
        # does not write it, or the two would race.
        rc = self.text["init.target.rc"]
        self.assertNotRegex(rc, r"(?m)^\s*write /sys/class/thermal/thermal_message/sconfig")
        board = (ROOT / "BoardConfigCommon.mk").read_text()
        for line in ("thermal_scene_node,/sys/class/thermal/thermal_message/sconfig",
                     "thermal_scene_interactive,30", "thermal_scene_idle,0"):
            self.assertIn(f"$(call soong_config_set,qti_power,{line})", board)
        for conf in ("thermal-per-normal.conf", "thermal-normal.conf", "thermal-map.conf"):
            self.assertIn(f"vendor/etc/{conf}", self.listed)
        # system:system owns the node (kernel mode 0664); the HAL runs as system.
        self.assertIn("chown system system /sys/class/thermal/thermal_message/sconfig", rc)
        te = (ROOT / "sepolicy/vendor/hal_power_default.te").read_text()
        self.assertIn("allow hal_power_default sysfs_thermal:file w_file_perms;", te)

    def test_health_hal_reports_the_usb_charger(self):
        # The stock charger driver reports its usb power supply as "Unknown"
        # until it knows the adapter type, and BatteryMonitor leaves such a
        # supply out of the chargers it scans for at start: the HAL reports the
        # online usb supply itself (QtiHealth::UpdateHealthInfo), so no restart
        # of the HAL is needed (it only helped with a charger connected then).
        main = (ROOT / "health/main.cpp").read_text()
        self.assertIn("void UpdateHealthInfo(HealthInfo* health_info) override;", main)
        self.assertIn("ndk::SharedRefBase::make<aidl::android::hardware::health::QtiHealth>", main)
        rc = (ROOT / "health/android.hardware.health-service.qti.rc").read_text()
        self.assertNotIn("restart vendor.health-default", rc)

    def test_wifi_country_is_not_forced_from_init(self):
        # init refuses exec of a system binary without a domain transition, even permissive:
        # the 6 GHz country is set by the WifiCountryOverride app (tests/test_wifi_country.py)
        for name, rc in self.text.items():
            self.assertNotIn("force-country-code", rc, name)

    def test_usb_gadget_without_diagnostic_functions(self):
        usb = self.text["init.qcom.usb.rc"]
        code = "\n".join(l for l in usb.splitlines() if not l.lstrip().startswith("#"))
        self.assertIsNone(re.search(r"diag|qdss|dpl|rmnet|gsi\.|cser\.|serial_cdev|usb\.sh", code))
        self.assertNotIn("persist.vendor.usb.config", code)
        for function in ("ffs.adb", "ffs.mtp", "ffs.ptp", "accessory.gs2", "audio_source.gs3", "midi.gs5"):
            self.assertIn(f"mkdir /config/usb_gadget/g1/functions/{function}", code)
        for config in ("adb", "mtp", "mtp,adb", "ptp", "ptp,adb", "rndis", "rndis,adb", "midi", "accessory"):
            self.assertIn(f"on property:sys.usb.config={config} && property:sys.usb.configfs=1", code)
        self.assertIn("import /vendor/etc/init/hw/init.qcom.usb.rc", self.text["init.qcom.rc"])
        self.assertIn("vendor.usb.use_ffs_mtp=1", (ROOT / "vendor.prop").read_text())
        # Without rmnet and DPL, QTI and ADPL (started by init.class_main.sh in
        # the tethered and concurrent data modes) have nothing to serve.
        self.assertNotIn("persist.vendor.data.mode=", (ROOT / "vendor.prop").read_text())

    def test_accessory_detection_follows_playback(self):
        # libar-pal.so (stock) sets the property; the stock init hands it to the charger driver.
        usb = self.text["init.qcom.usb.rc"]
        for value in ("0", "1"):
            self.assertIn(f"on property:vendor.audio.usb_cctoggle={value}\n"
                          f"    write /sys/class/qcom-battery/screen_cctog {value}\n", usb)
        self.assertIn("vendor/lib64/libar-pal.so", self.listed)

    def test_vendor_dlkm_loading_and_dsp_boot(self):
        for path in ("vendor/etc/init/hw/init.qti.kernel.rc", "vendor/bin/vendor_modprobe.sh",
                     "vendor/bin/init.class_main.sh", "vendor/bin/pm-service"):
            self.assertIn(path, self.listed)
        self.assertIn("mount_all /vendor/etc/fstab.qcom --early", self.text["init.target.rc"])
        self.assertIn("mount_all /vendor/etc/fstab.qcom --late", self.text["init.target.rc"])


if __name__ == "__main__":
    unittest.main()
