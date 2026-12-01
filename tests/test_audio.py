"""Audio policy files of AOSP that the device audio policy includes."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# On Android 17 frameworks/av provides them to vendors as the root-namespace
# modules aosp_*.xml, each enabled by a frameworks_av Soong config variable.
# Importing the frameworks/av/services/audiopolicy/config namespace instead adds
# install rules for every file of it, which collide with the stock files copied
# to /vendor/etc (audio_policy_volumes.xml).
REQUIRED = {
    "aosp_default_volume_tables.xml": "use_aosp_default_volume_tables",
    "aosp_r_submix_audio_policy_configuration.xml":
        "use_aosp_r_submix_audio_policy_configuration",
}
NAMESPACE = "frameworks/av/services/audiopolicy/config"


class AudioPolicyFilesTest(unittest.TestCase):
    def setUp(self):
        self.common = (ROOT / "common.mk").read_text()

    def test_aosp_policy_files_are_installed_and_enabled(self):
        packages = set(re.findall(r"^\s+([\w.@-]+\.xml)\b", self.common, re.M))
        for module, variable in REQUIRED.items():
            self.assertIn(module, packages)
            self.assertIn(
                f"$(call soong_config_set_bool,frameworks_av,{variable},true)", self.common)

    def test_config_namespace_is_not_imported(self):
        self.assertNotIn(NAMESPACE, self.common)

    def test_stock_audio_policy_volumes_is_not_replaced(self):
        packages = set(re.findall(r"^\s+([\w.@-]+\.xml)\b", self.common, re.M))
        self.assertFalse({"audio_policy_volumes.xml", "aosp_audio_policy_volumes.xml"} & packages)


if __name__ == "__main__":
    unittest.main()
