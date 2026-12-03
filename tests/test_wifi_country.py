"""The Wi-Fi country override that turns on the 6 GHz channels of the QCA6490

With a Chilean SIM the Wi-Fi country comes from telephony (CL), which has no 6 GHz
channels in the driver, and only an override beats it (WifiCountryCode.pickCountryCode
of packages/modules/Wifi). WifiCountryOverride sets it at every boot through
WifiManager.setOverrideCountryCode, which needs MANAGE_WIFI_COUNTRY_CODE, a signature
permission of the platform
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "wificountry"


class WifiCountryTest(unittest.TestCase):
    def test_app_is_platform_signed_in_system_ext(self):
        bp = (APP / "Android.bp").read_text()
        self.assertIn('name: "WifiCountryOverride"', bp)
        self.assertIn('certificate: "platform"', bp)
        self.assertIn("platform_apis: true", bp)
        self.assertIn("system_ext_specific: true", bp)

    def test_manifest_asks_for_the_permission_and_both_boot_broadcasts(self):
        mf = (APP / "AndroidManifest.xml").read_text()
        self.assertIn('android.permission.MANAGE_WIFI_COUNTRY_CODE', mf)
        self.assertIn('android.permission.RECEIVE_BOOT_COMPLETED', mf)
        self.assertIn('android.intent.action.LOCKED_BOOT_COMPLETED', mf)
        self.assertIn('android.intent.action.BOOT_COMPLETED', mf)
        # A receiver of system broadcasts declared in the manifest must be exported
        self.assertRegex(mf, r'android:name="\.BootReceiver"\s+android:directBootAware="true"\s+android:exported="true"')

    def test_receiver_sets_the_us_override(self):
        src = (APP / "src/org/pixelexperience/wificountry/BootReceiver.java").read_text()
        self.assertIn('COUNTRY = "US"', src)
        self.assertIn("wifi.setOverrideCountryCode(COUNTRY)", src)
        self.assertIn("package org.pixelexperience.wificountry;", src)

    def test_product_ships_the_app(self):
        mk = (ROOT / "common.mk").read_text()
        self.assertRegex(mk, r"PRODUCT_PACKAGES \+= \\\n    WifiCountryOverride\n")


if __name__ == "__main__":
    unittest.main()
