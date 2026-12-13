"""Audio policy files of AOSP that the device audio policy includes."""
import re
import sys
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


class BluetoothAudioTest(unittest.TestCase):
    """Android 17 accepts only the AIDL Bluetooth Audio HAL at level 7: the
    AOSP provider runs in the audio service, the stock PAL offloads A2DP
    through the HIDL session library built from source, which forwards it to
    the AIDL provider."""

    def setUp(self):
        self.common = (ROOT / "common.mk").read_text()
        self.listed = (ROOT / "proprietary-files.txt").read_text()

    def test_provider_session_and_module_are_built_64_bit(self):
        for module in ("android.hardware.bluetooth.audio-impl", "audio.bluetooth.default",
                       "libbluetooth_audio_session"):
            self.assertRegex(self.common, rf"(?m)^\s+{re.escape(module)}:64( \\)?$", module)

    def test_stock_hidl_session_is_not_shipped(self):
        self.assertNotIn("vendor/lib64/libbluetooth_audio_session.so|", self.listed)
        # The PAL offload library that links it stays stock.
        self.assertIn("vendor/lib64/btaudio_offload_if.so|", self.listed)

    def test_stock_encoder_plugins_are_shipped(self):
        # PAL loads the A2DP and LE audio encoder plugins by name when a
        # stream starts; without them the DSP encoder is not configured.
        for lib in ("lib_bt_aptx.so", "lib_bt_ble.so", "lib_bt_bundle.so", "lib_bt_lhdc.so"):
            self.assertIn(f"vendor/lib64/{lib}|", self.listed)

    def test_primary_hal_gets_the_android_12_ahandler(self):
        # The AudioDevice EventHandler of the stock primary HAL posts the
        # spatial audio state to the ADSP; with the Android 17 AHandler it
        # spins at 100% CPU without delivering a message.
        sys.path.insert(0, str(ROOT / "tools"))
        from blob_fixups import FIXUPS
        self.assertIn("vendor/lib64/hw/audio.primary.taro.so|", self.listed)
        self.assertIn(("replace_needed", "libstagefright_foundation.so", "libsfoundation_v31.so"),
                      FIXUPS["vendor/lib64/hw/audio.primary.taro.so"])

    def test_audio_service_is_64_bit(self):
        # The provider is loaded into the audio service: same ABI as the
        # stock PAL and btaudio_offload_if (lib64 only).
        self.assertIn("$(call soong_config_set,android_hardware_audio,run_64bit,true)", self.common)

    def test_a2dp_offload_is_on_as_in_stock(self):
        vendor = (ROOT / "vendor.prop").read_text()
        for line in ("ro.bluetooth.a2dp_offload.supported=true",
                     "persist.bluetooth.a2dp_offload.disabled=false"):
            self.assertRegex(vendor, rf"(?m)^{re.escape(line)}$")


if __name__ == "__main__":
    unittest.main()
