"""Audio policy files of AOSP that the device audio policy includes."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# prebuilt_etc modules of frameworks/av/services/audiopolicy/config, which is a
# Soong namespace on Android 17: listed in PRODUCT_PACKAGES they are installed
# only when the namespace is in PRODUCT_SOONG_NAMESPACES.
NAMESPACE = "frameworks/av/services/audiopolicy/config"
MODULES = {"default_volume_tables.xml", "r_submix_audio_policy_configuration.xml",
           "audio_policy_volumes.xml", "usb_audio_policy_configuration.xml",
           "a2dp_in_audio_policy_configuration_7_0.xml",
           "bluetooth_audio_policy_configuration_7_0.xml"}


class AudioPolicyFilesTest(unittest.TestCase):
    def test_namespace_of_the_aosp_policy_files_is_imported(self):
        common = (ROOT / "common.mk").read_text()
        packages = set(re.findall(r"^\s+([\w.@-]+\.xml)\b", common, re.M))
        self.assertTrue(packages & MODULES, "common.mk installs no AOSP audio policy file")
        namespaces = re.findall(r"PRODUCT_SOONG_NAMESPACES \+= \\\n((?:\s+\S+(?: \\)?\n)+)", common)
        self.assertIn(NAMESPACE, " ".join(namespaces))


if __name__ == "__main__":
    unittest.main()
