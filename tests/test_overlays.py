# SPDX-License-Identifier: Apache-2.0
"""Runtime resource overlays (overlay/): structure, build wiring and names.

Every resource an overlay sets must exist in its target on Android 17: a name
the target no longer defines is silently ignored at runtime, so the value
would just be lost. The names below were checked against android-17.0.0_r1
(frameworks/base core/res and packages/SystemUI, packages/apps/Settings,
SettingsProvider, packages/modules/Wifi ServiceWifiResources, packages/services/
Telephony); add a name here only after checking it there. CarrierConfig is
overlaid with its res/xml/vendor.xml (DefaultCarrierConfigService). docs/OVERLAYS.md explains the values.
"""
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"

VERIFIED_A17 = {
    "android": set("""
        config_ambientBrighteningThresholds config_ambientDarkeningThresholds config_ambientThresholdLevels
        config_availableColorModes config_displayWhiteBalanceDisplayPrimaries
        config_autoBrightnessBrighteningLightDebounce config_autoBrightnessDarkeningLightDebounce
        config_autoBrightnessLcdBacklightValues config_autoBrightnessLevels config_automatic_brightness_available
        config_carrier_volte_available config_defaultPeakRefreshRate config_defaultRefreshRate
        config_dozeUdfpsLongPressSensorType config_screen_off_udfps_default_on config_screen_off_udfps_enabled
        config_default_cellular_usage_setting config_device_volte_available config_device_vt_available
        config_device_wfc_ims_available config_enable_iwlan_handover_policy config_enhanced_iwlan_handover_check
        config_qualified_networks_service_package config_wlan_data_service_package
        config_wlan_network_service_package
        config_dozeAfterScreenOffByDefault config_dozeAlwaysOnDisplayAvailable config_dozeAlwaysOnEnabled
        config_dozeComponent config_enableBurnInProtection config_hotswapCapable config_mainBuiltInDisplayCutout
        config_network_type_tcp_buffers config_num_physical_slots config_powerDecoupleAutoSuspendModeFromDisplay
        config_screenBrightnessDimFloat config_screenBrightnessDoze config_screenBrightnessDozeFloat config_screenBrightnessSettingDefaultFloat
        config_screenBrightnessSettingMaximumFloat config_screenBrightnessSettingMinimumFloat
        config_setColorTransformAccelerated config_showNavigationBar config_sms_enabled_locking_shift_tables
        config_sms_enabled_single_shift_tables config_stkNoAlphaUsrCnf config_supportAudioSourceUnprocessed
        config_supportDoubleTapSleep config_supportDoubleTapWake
        config_switch_phone_on_voice_reg_state_change config_telephony5gNonStandalone config_telephony5gStandalone
        config_unplugTurnsOnScreen
        config_useDevInputEventForAudioJack config_voice_data_sms_auto_fallback config_wifiDisplaySupportsProtectedBuffers
        config_defaultAlarmVibrationIntensity config_defaultNotificationVibrationIntensity
        config_defaultRingVibrationIntensity
        rounded_corner_radius rounded_corner_radius_bottom rounded_corner_radius_top skip_restoring_network_selection
        status_bar_height_default status_bar_height_landscape status_bar_height_portrait
    """.split()) | {
        # PixelExperience-Reborn frameworks/base (ColorDisplayService display calibration)
        "config_displayCalibrationNativeColorModes",
        # PixelExperience-Reborn frameworks/base (DisplayModeDirector doze refresh rate cap)
        "config_maxRefreshRateInDoze",
        # PixelExperience-Reborn frameworks/base (DisplayContent: the density follows a forced size)
        "config_densityFollowsForcedSize",
        # PixelExperience-Reborn frameworks/base (vibrator: primitives played with predefined effects)
        "config_vibratorPrimitiveEmulation",
        # PixelExperience-Reborn frameworks/base (face HAL of the HyperOS face engine)
        "config_faceMiuiEngine",
        # core/res strings.xml: the texts of the vendor codes of the face HAL
        "face_acquired_vendor", "face_error_vendor",
        # PixelExperience-Reborn frameworks/base (PermissionManager: no camera privacy
        # indicator for the face engine)
        "config_faceUnlockCameraPackage",
    },
    "com.android.systemui": {"doze_display_state_supported", "rounded_corner_content_padding",
                             "quick_settings_tiles_stock", "quick_settings_tiles_default",
                             "quick_settings_tiles_default_split", "pixel_pitch",
                             "config_udfpsSensorRing", "keyguard_indication_margin_bottom",
                             "keyguard_indication_text_min_height",
                             # PixelExperience-Reborn frameworks/base (pe_keyguard_indication.xml)
                             "keyguard_indication_area_text_size",
                             # config.xml, and PixelExperience-Reborn frameworks/base (CameraIntents)
                             "config_cameraGesturePackage", "config_cameraGestureActivity",
                             # PixelExperience-Reborn frameworks/base (pe_keyguard_top_lock.xml)
                             "config_keyguardLockIconOnTop"},
    "com.android.phone": {"config_ims_mmtel_package", "config_ims_rcs_package"},
    "com.android.carrierconfig": set(),
    "com.android.settings": {"config_network_scan_helper_max_search_time_sec", "config_show_smooth_display",
                             "config_color_mode_options_values", "config_vibration_supported_intensity_levels",
                             # PixelExperience-Reborn packages/apps/Settings (pe_touch_polling_config.xml)
                             "config_pe_supportsHighTouchPollingRate",
                             # face enrollment (config.xml) and PixelExperience-Reborn
                             # packages/apps/Settings (pe_face_unlock_config.xml)
                             "config_face_intro_show_less_secure", "config_face_intro_show_require_eyes",
                             "config_face_attention_supported", "config_face_enroll_sensor_draws_preview",
                             # face education screen (config.xml) and its expressive animation
                             # (PixelExperience-Reborn packages/apps/Settings, pe_face_unlock_config.xml)
                             "config_face_education_use_lottie", "config_face_education_expressive_animation"},
    "com.android.providers.settings": {"def_device_name_simple", "def_screen_brightness_automatic_mode"},
    # PixelExperience-Reborn packages/apps/ScreenResolution (res/values/config.xml)
    "org.pixelexperience.screenresolution": {"config_partialUpdateAvailable", "config_publishMiuiResolution"},
    "com.android.wifi.resources": set("""
        config_wifi5ghzSupport config_wifi6ghzSupport config_wifiAllowMultipleNetworksOnSameAwareNdi
        config_wifiApplicationCentricQosPolicyFeatureEnabled
        config_wifiCharsetsForSsidTranslation config_wifiDelayDisconnectOnImsLostMs
        config_wifiDisableReasonByWrongPasswordThreshold config_wifiDriverSupportedNl80211RegChangedEvent
        config_wifiEnablePartialInitialScan config_wifiForcedSoftApRestartWhenCountryCodeChanged
        config_wifiHardwareSoftapMaxClientCount config_wifiMaxNumWifiConfigurations
        config_wifiNetworkCentricQosPolicyFeatureEnabled config_wifiSaeH2eSupported config_wifiSaeUpgradeOffloadEnabled
        config_wifiSoftApDynamicCountryCodeUpdateSupported config_wifiSoftap2gChannelList config_wifiSoftap6ghzSupported
        config_wifiSoftapAcsIncludeDfs config_wifiSoftapHeSuBeamformeeSupported config_wifiSoftapHeSuBeamformerSupported
        config_wifiSoftapIeee80211axSupported config_wifiSoftapOweSupported config_wifiSoftapOweTransitionSupported
        config_wifiStaDynamicCountryCodeUpdateSupported config_wifiUseHalApiToDisableFwRoaming
        config_wifi_background_scan_support config_wifi_connected_mac_randomization_supported
        config_wifi_only_link_same_credential_configurations config_wifi_p2p_mac_randomization_supported
        config_wifi_softap_acs_supported config_wifi_softap_ieee80211ac_supported config_wifi_softap_sae_supported
        config_wifi_tcp_buffers wifi_tether_configure_ssid_default
    """.split()),
}
# Stock names Android 17 removed or renamed: they must not come back.
# (config_wifi5ghzSupport and config_wifi6ghzSupport are not here: android-17.0.0_r1 still
# defines and uses them, false by default, and the SoftAP channel lists need them.)
GONE_IN_A17 = {"config_dozeAfterScreenOff", "config_globallyDisabledComponents", "config_ntpServer",
               "config_bluetooth_le_peripheral_mode_supported",
               "config_lockscreenAntiFalsingClassifierEnabled", "config_gesture_settings_enabled"}
# Not set yet: the stock nits curve (no nits-to-backlight map), see docs/OVERLAYS.md.
DEFERRED = {"config_autoBrightnessDisplayValuesNits"}


def overlays(root):
    """name -> (directory, manifest attributes, Android.bp text)."""
    out = {}
    for manifest in sorted((root / "overlay").glob("*/AndroidManifest.xml")):
        tree = ET.parse(manifest).getroot()
        overlay = tree.find("overlay")
        attrs = {k.replace(ANDROID_NS, ""): v for k, v in overlay.attrib.items()}
        attrs["package"] = tree.get("package")
        out[manifest.parent.name] = (manifest.parent, attrs, (manifest.parent / "Android.bp").read_text())
    return out


def resources(directory):
    for f in sorted((directory / "res").glob("values*/*.xml")):
        for element in ET.parse(f).getroot():
            yield f, element


def packages(mk):
    text = mk.read_text()
    return set(re.findall(r"^\s+(\w+)(?: \\)?$", text, re.M))


def check_tree(case, root, partition, mk, min_priority, max_priority):
    found = overlays(root)
    case.assertTrue(found, f"no overlays in {root}")
    listed = packages(mk)
    seen_packages = set()
    for name, (directory, attrs, bp) in found.items():
        with case.subTest(overlay=name):
            case.assertRegex(bp, rf'runtime_resource_overlay \{{\s+name: "{name}",\s+{partition}: true,\s+\}}')
            case.assertIn(name, listed, f"{name} is not in PRODUCT_PACKAGES of {mk.name}")
            case.assertEqual(attrs.get("isStatic"), "true")
            if attrs["targetPackage"] == "com.android.wifi.resources":
                # ServiceWifiResources declares its overlayable as "WifiCustomization": without
                # targetName idmap2 maps no resource and the overlay is never applied
                case.assertEqual(attrs.get("targetName"), "WifiCustomization")
            case.assertTrue(min_priority <= int(attrs["priority"]) <= max_priority, attrs["priority"])
            case.assertNotIn(attrs["package"], seen_packages)
            seen_packages.add(attrs["package"])
            target = attrs["targetPackage"]
            case.assertIn(target, VERIFIED_A17)
            if "requiredSystemPropertyName" in attrs:
                case.assertEqual(attrs["requiredSystemPropertyName"], "ro.boot.hwc")
                case.assertIn(attrs["requiredSystemPropertyValue"], {"CN", "GL"})
            names = []
            for f, element in resources(directory):
                n = element.get("name")
                case.assertIn(n, VERIFIED_A17[target], f"{f}: {n} is not checked against Android 17")
                case.assertNotIn(n, GONE_IN_A17 | DEFERRED)
                names.append((f.parent.name, n))
            case.assertEqual(len(names), len(set(names)), "duplicate resource")
    return found


class OverlayTest(unittest.TestCase):
    def test_common_overlays(self):
        found = check_tree(self, ROOT, "vendor", ROOT / "common.mk", 100, 100)
        self.assertEqual(set(found), {"CarrierConfigResSm8450", "FrameworksResSm8450", "SettingsResSm8450",
                                      "SystemUIResSm8450", "TelephonyResSm8450", "WifiResSm8450"})

    def test_ims_services_are_the_shipped_apps(self):
        # The ImsService and IWLAN packages the overlays name are the stock apps in the list.
        listed = (ROOT / "proprietary-files.txt").read_text()
        phone = ET.parse(ROOT / "overlay/TelephonyResSm8450/res/values/config.xml").getroot()
        values = {e.get("name"): e.text for e in phone}
        self.assertEqual(values, {"config_ims_mmtel_package": "org.codeaurora.ims",
                                  "config_ims_rcs_package": "vendor.qti.imsrcs"})
        self.assertIn("system_ext/priv-app/ims/ims.apk", listed)
        self.assertIn("system_ext/app/ImsRcsService/ImsRcsService.apk", listed)
        fw = ET.parse(ROOT / "overlay/FrameworksResSm8450/res/values/config.xml").getroot()
        for key in ("config_wlan_data_service_package", "config_wlan_network_service_package",
                    "config_qualified_networks_service_package"):
            self.assertEqual(fw.find(f"string[@name='{key}']").text, "vendor.qti.iwlan")
        self.assertIn("vendor/app/IWlanService/IWlanService.apk", listed)

    def test_wired_headphones_come_from_the_input_device(self):
        # WiredAccessoryManager (android-17.0.0_r1) watches the h2w switch of old kernels unless
        # this is true; the jack of wcd938x is an input device (SW_HEADPHONE_INSERT).
        root = ET.parse(ROOT / "overlay/FrameworksResSm8450/res/values/config.xml").getroot()
        self.assertEqual(root.find("bool[@name='config_useDevInputEventForAudioJack']").text, "true")

    def test_carrier_config_is_a_carrier_config_list(self):
        root = ET.parse(ROOT / "overlay/CarrierConfigResSm8450/res/xml/vendor.xml").getroot()
        self.assertEqual(root.tag, "carrier_config_list")
        self.assertTrue(root.findall("carrier_config"))
        for config in root.findall("carrier_config"):
            for attr in ("mcc", "mnc"):
                if config.get(attr) is not None:
                    self.assertRegex(config.get(attr), r"^\d{2,3}$")

    def test_lte_plus_icon_is_shown_for_every_carrier(self):
        """Android hides the LTE+ icon of carrier aggregation unless the carrier
        config clears hide_lte_plus_data_icon_bool; the default block (no mcc)
        clears it and no carrier sets it back."""
        root = ET.parse(ROOT / "overlay/CarrierConfigResSm8450/res/xml/vendor.xml").getroot()
        default = [c for c in root.findall("carrier_config") if c.get("mcc") is None][0]
        self.assertEqual(default.find("boolean[@name='hide_lte_plus_data_icon_bool']")
                         .get("value"), "false")
        for e in root.iter("boolean"):
            if e.get("name") == "hide_lte_plus_data_icon_bool":
                self.assertEqual(e.get("value"), "false")

    def test_lte_data_icon_reads_4g(self):
        """The default block shows LTE as "4G" and LTE carrier aggregation as "4G+"
        (MobileMappings.mapIconSets: show_4g_for_lte_data_icon_bool with LTE+ shown), so
        the RAT icon does not repeat the "LTE" of the VoLTE icon. 3G stays 3G."""
        root = ET.parse(ROOT / "overlay/CarrierConfigResSm8450/res/xml/vendor.xml").getroot()
        default = [c for c in root.findall("carrier_config") if c.get("mcc") is None][0]
        bools = {e.get("name"): e.get("value") for e in default.findall("boolean")}
        self.assertEqual(bools.get("show_4g_for_lte_data_icon_bool"), "true")
        self.assertNotEqual(bools.get("show_4g_for_3g_data_icon_bool"), "true")
        self.assertNotEqual(bools.get("show_4glte_for_lte_data_icon_bool"), "true")

    def test_mcc_overrides_are_complete(self):
        directory = ROOT / "overlay/FrameworksResSm8450/res"
        for d in directory.glob("values-mcc*"):
            names = {e.get("name") for e in ET.parse(d / "config.xml").getroot()}
            self.assertEqual(names, {"config_sms_enabled_single_shift_tables",
                                     "config_sms_enabled_locking_shift_tables"}, d.name)

    def test_chinese_ssid_charset_is_one_item(self):
        root = ET.parse(ROOT / "overlay/WifiResSm8450/res/values/config.xml").getroot()
        charsets = root.find("string-array[@name='config_wifiCharsetsForSsidTranslation']")
        self.assertEqual([i.text for i in charsets], ["zh,GBK"])

    def test_wifi_5_and_6_ghz_bands_are_supported(self):
        # ApConfigUtil.isSoftApBandSupported (android-17.0.0_r1) needs the band flag and the SoftAP
        # flag: with config_wifi5ghzSupport false (the default) the SoftAP channel list of 5 GHz
        # stays empty. The stock WifiResTarget_spf sets both band flags and the 6 GHz SoftAP one;
        # the 5 GHz SoftAP flag is true by default and must stay so.
        root = ET.parse(ROOT / "overlay/WifiResSm8450/res/values/config.xml").getroot()
        bools = {e.get("name"): e.text for e in root.findall("bool")}
        for name in ("config_wifi5ghzSupport", "config_wifi6ghzSupport", "config_wifiSoftap6ghzSupported"):
            self.assertEqual(bools.get(name), "true", name)
        self.assertNotEqual(bools.get("config_wifiSoftap5ghzSupported"), "false")


if __name__ == "__main__":
    unittest.main()
