# SPDX-License-Identifier: Apache-2.0
#
# PixelExperience-Reborn Android 17: product configuration shared by the
# Xiaomi SM8450/SM8475 (taro) devices of this project (mondrian).
#
# Every component has a verified source (stock OS3.0.8.0 file with its
# SHA-256, AOSP 17 or an organization fork), a partition owner and a VINTF
# entry that the Android 17 level 7 matrix accepts (docs/A17_HAL_MATRIX.md).

# Soong namespace of this tree (imported by the vendor build rules).
PRODUCT_SOONG_NAMESPACES += \
    device/xiaomi/sm8450-common

# Proprietary files of the stock OS3.0.8.0 firmware (reproduced from the
# official OTA by tools/extract_proprietary.py; rules by setup-makefiles.py).
$(call inherit-product, vendor/xiaomi/sm8450-common/sm8450-common-vendor.mk)

# The vendor partition carries the stock Android 12 vendor files (vendor API
# level 31): a frozen (GRF) vendor, as the stock ro.board.first_api_level=31.
# BOARD_API_LEVEL itself is set by the Android 17 build system only.
BOARD_SHIPPING_API_LEVEL := 31

# Hardware features of the platform: the Android 17 definitions of
# frameworks/native, the set the stock OS3.0.8.0 vendor declares. NFC, IR and
# fingerprint are declared by the device together with their HALs.
PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/handheld_core_hardware.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/handheld_core_hardware.xml \
    frameworks/native/data/etc/android.hardware.audio.low_latency.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.audio.low_latency.xml \
    frameworks/native/data/etc/android.hardware.bluetooth.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.bluetooth.xml \
    frameworks/native/data/etc/android.hardware.bluetooth_le.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.bluetooth_le.xml \
    frameworks/native/data/etc/android.hardware.keystore.app_attest_key.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.keystore.app_attest_key.xml \
    frameworks/native/data/etc/android.hardware.location.gps.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.location.gps.xml \
    frameworks/native/data/etc/android.hardware.opengles.aep.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.opengles.aep.xml \
    frameworks/native/data/etc/android.hardware.se.omapi.uicc.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.se.omapi.uicc.xml \
    frameworks/native/data/etc/android.hardware.telephony.cdma.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.telephony.cdma.xml \
    frameworks/native/data/etc/android.hardware.telephony.gsm.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.telephony.gsm.xml \
    frameworks/native/data/etc/android.hardware.telephony.ims.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.telephony.ims.xml \
    frameworks/native/data/etc/android.hardware.touchscreen.multitouch.jazzhand.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.touchscreen.multitouch.jazzhand.xml \
    frameworks/native/data/etc/android.hardware.usb.accessory.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.usb.accessory.xml \
    frameworks/native/data/etc/android.hardware.usb.host.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.usb.host.xml \
    frameworks/native/data/etc/android.hardware.vulkan.compute-0.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.vulkan.compute.xml \
    frameworks/native/data/etc/android.hardware.vulkan.level-1.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.vulkan.level.xml \
    frameworks/native/data/etc/android.hardware.vulkan.version-1_1.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.vulkan.version.xml \
    frameworks/native/data/etc/android.hardware.wifi.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.xml \
    frameworks/native/data/etc/android.hardware.wifi.direct.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.direct.xml \
    frameworks/native/data/etc/android.hardware.wifi.passpoint.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.passpoint.xml \
    frameworks/native/data/etc/android.software.ipsec_tunnels.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.ipsec_tunnels.xml \
    frameworks/native/data/etc/android.software.midi.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.midi.xml \
    frameworks/native/data/etc/android.software.opengles.deqp.level-2021-03-01.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.opengles.deqp.level.xml \
    frameworks/native/data/etc/android.software.sip.voip.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.sip.voip.xml \
    frameworks/native/data/etc/android.software.verified_boot.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.verified_boot.xml \
    frameworks/native/data/etc/android.software.vulkan.deqp.level-2021-03-01.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.vulkan.deqp.level.xml

# ART userfaultfd GC: the kernel is GKI android12-5.10 with
# CONFIG_USERFAULTFD=y and MREMAP_DONTUNMAP, the case the Android 17 build
# names for PRODUCT_ENABLE_UFFD_GC := true. The kernel and its VINTF check
# are mondrian's (the stock GKI 5.10.236, device.mk).
PRODUCT_ENABLE_UFFD_GC := true

# KeyMint version 1, as the stock KeyMint HAL implements (feature version 100).
PRODUCT_PACKAGES += \
    android.hardware.hardware_keystore_V1.xml

# vndservicemanager: the stock display, camera, perf and QMS services talk over
# /dev/vndbinder. Without it the composer waits forever and SurfaceFlinger
# never starts (init: "service vndservicemanager not found").
PRODUCT_PACKAGES += \
    vndservicemanager

# Wi-Fi country US at every boot, so the QCA6490 driver offers 6 GHz (wificountry/).
PRODUCT_PACKAGES += \
    WifiCountryOverride

# Wi-Fi supplicant and SoftAP, AIDL (BoardConfigCommon.mk selects the driver).
PRODUCT_PACKAGES += \
    hostapd \
    wpa_supplicant

# Runtime resource overlays of the SoC (overlay/, vendor): the values of the
# stock OS3.0.8.0 QTI common overlays that Android 17 still defines
# (docs/OVERLAYS.md). The device tree adds its display and model overlays.
PRODUCT_PACKAGES += \
    CarrierConfigResSm8450 \
    FrameworksResSm8450 \
    SettingsResSm8450 \
    SystemUIResSm8450 \
    TelephonyResSm8450 \
    WifiResSm8450

# IMS (VoLTE, video calling, Wi-Fi calling) on the stock Qualcomm stack: the
# ImsService org.codeaurora.ims, QtiTelephony, qcrilmsgtunnel and the RCS
# service are stock system_ext apps (proprietary-files.txt, IMS section) that
# talk to qcrilNrd and imsdaemon. Their shared libraries come from
# vendor/codeaurora/telephony (Qualcomm LA.QSSI.17.0, built for Android 17);
# the Xiaomi apps also need TelephonyBaseUtilsStub on the boot classpath
# (hardware/xiaomi/telephony, root Soong namespace) and QtiTelephonyCompat
# (telephony/). The overlays name the ImsService and the
# IWLAN services for telephony.
PRODUCT_PACKAGES += \
    extphonelib \
    extphonelib-product \
    extphonelib.xml \
    extphonelib_product.xml \
    ims-ext-common \
    ims_ext_common.xml \
    qti-telephony-hidl-wrapper \
    qti-telephony-hidl-wrapper-prd \
    qti_telephony_hidl_wrapper.xml \
    qti_telephony_hidl_wrapper_prd.xml \
    qti-telephony-utils \
    qti-telephony-utils-prd \
    qti_telephony_utils.xml \
    qti_telephony_utils_prd.xml \
    QtiTelephonyCompat \
    xiaomi-telephony-stub

PRODUCT_BOOT_JARS += \
    xiaomi-telephony-stub

# AOSP-owned storage, generic ramdisk and virtual A/B with vendor_boot.
# These are platform make fragments, not LineageOS product inheritance.
$(call inherit-product, $(SRC_TARGET_DIR)/product/emulated_storage.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/generic_ramdisk.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/virtual_ab_ota/launch_with_vendor_ramdisk.mk)

# fstab: stock-derived (see the header of rootdir/etc/fstab.qcom and
# tools/validate_fstab.py). Like stock, the same file is the first-stage fstab
# of vendor_boot and vendor/etc/fstab.qcom; recovery uses it too.
PRODUCT_COPY_FILES += \
    device/xiaomi/sm8450-common/rootdir/etc/fstab.qcom:$(TARGET_COPY_OUT_VENDOR)/etc/fstab.qcom \
    device/xiaomi/sm8450-common/rootdir/etc/fstab.qcom:$(TARGET_COPY_OUT_VENDOR_RAMDISK)/first_stage_ramdisk/fstab.qcom

# Platform init of the stock OS3.0.8.0 vendor for taro, kept to what this
# build ships (rootdir/etc): init.qcom.rc (ro.hardware=qcom) imports
# init.qcom.usb.rc (USB gadget, no diagnostic functions) and init.target.rc,
# which imports init.qti.kernel.rc.
PRODUCT_COPY_FILES += \
    device/xiaomi/sm8450-common/rootdir/etc/init.qcom.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/hw/init.qcom.rc \
    device/xiaomi/sm8450-common/rootdir/etc/init.target.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/hw/init.target.rc \
    device/xiaomi/sm8450-common/rootdir/etc/init.qcom.usb.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/hw/init.qcom.usb.rc \
    device/xiaomi/sm8450-common/rootdir/etc/charger_fstab.qti:$(TARGET_COPY_OUT_VENDOR)/etc/charger_fw_fstab.qti

# Color libraries of the composer's snapdragoncolor manager (QDCM only).
PRODUCT_COPY_FILES += \
    device/xiaomi/sm8450-common/rootdir/etc/snapdragon_color_libs_config.xml:$(TARGET_COPY_OUT_VENDOR)/etc/snapdragon_color_libs_config.xml

# Power: the Qualcomm power HAL (vendor/qcom/opensource/power, AIDL power 3,
# with its own rc and VINTF fragment). Android 17 needs an IPower service: with
# none, HintManagerService reads SupportInfo.headroom of a null SupportInfo and
# system_server crash-loops at boot. The stock service is AIDL power 1, below
# FCM level 7; the source one sends the boosts of the framework (interaction,
# launch, display on/off, expensive rendering) to the stock perf HAL through
# libqti-perfd-client, as stock does.
PRODUCT_PACKAGES += \
    android.hardware.power-service-qti

# Thermal: the Qualcomm thermal AIDL service (hardware/qcom-caf/thermal
# of LA.VENDOR.16.2.9.r1-06100-WAIPIO.QSSI17.0, AIDL thermal 3, with its own rc
# and VINTF fragment), with the skin sensor of mondrian. The stock HIDL 2.0
# service is not shipped: its cape configuration names xo-therm and vbat, which
# this board has not, and one missing sensor leaves it with none ("ThermalHAL
# not initialized properly", on stock too), so the framework had no
# temperatures and no thermal status.
PRODUCT_PACKAGES += \
    android.hardware.thermal-service.qti

# Vibrator: the HAL is the device tree's (mondrian: the stock HyperOS one,
# IVibrator/vibratorfeature, with the waveforms tuned for its motor). The
# Qualcomm vibrator AIDL service of vendor/qcom/opensource/vibrator is not
# shipped: a "default" instance would be taken first by the framework. The
# haptics input devices of the stock kernel (qcom-hv-haptics, an EV_FF device
# the vibrator HAL drives) are excluded from the input framework, as stock.
PRODUCT_COPY_FILES += \
    vendor/qcom/opensource/vibrator/excluded-input-devices.xml:$(TARGET_COPY_OUT_VENDOR)/etc/excluded-input-devices.xml

# Health: the Qualcomm health AIDL service (health/, from healthd-ext of the
# Waipio QSSI17.0 release), on the Android 17 health library. The battery
# power supply of the Qualcomm charger driver appears only when the ADSP is up,
# after the HAL class starts; this service waits for it, while the AOSP example
# scans once and reports "battery none" (battery level "?" in the status bar).
# It also runs the off-mode charger (class charger) and the recovery service.
# health/ is in the namespace of this tree (Android.bp).
PRODUCT_PACKAGES += \
    android.hardware.health-service.qti \
    android.hardware.health-service.qti_recovery

# Audio: the AOSP 17 audio service (HIDL audio 7.0, effects 7.0, sound
# trigger 2.3) loading the stock audio.primary.taro, sound_trigger.primary.taro
# and effect modules, 64-bit like the stock service; the stock socket of the
# ultrasound proximity sensor (rootdir/etc/init). The audio configuration of
# the SKU comes from the device (sku_cape on mondrian).
$(call soong_config_set,android_hardware_audio,run_64bit,true)
# default_volume_tables.xml and r_submix_audio_policy_configuration.xml, which
# the audio policy includes, come from frameworks/av on Android 17 as the
# vendor modules aosp_*.xml, enabled by these Soong config variables (as in
# frameworks/av/services/audiopolicy/audio_policy_config_vendor_1.mk). The
# rest of the policy, audio_policy_volumes.xml included, is the stock one.
$(call soong_config_set_bool,frameworks_av,use_aosp_default_volume_tables,true)
$(call soong_config_set_bool,frameworks_av,use_aosp_r_submix_audio_policy_configuration,true)
PRODUCT_PACKAGES += \
    android.hardware.audio.service \
    android.hardware.audio@7.0-impl \
    android.hardware.audio.effect@7.0-impl \
    android.hardware.soundtrigger@2.3-impl \
    audio.r_submix.default \
    audio.usb.default \
    aosp_default_volume_tables.xml \
    aosp_r_submix_audio_policy_configuration.xml \
    libbundlewrapper \
    libdownmix \
    libdynproc \
    libeffectproxy \
    libldnhncr \
    libreverbwrapper \
    libvisualizer
PRODUCT_COPY_FILES += \
    device/xiaomi/sm8450-common/rootdir/etc/init/android.hardware.audio.service_sm8450.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/android.hardware.audio.service_sm8450.rc

# Bluetooth audio. Android 17 accepts only the AIDL Bluetooth Audio HAL at
# level 7, not the stock HIDL 2.0 one: the AOSP provider
# (android.hardware.bluetooth.audio-impl, with its VINTF fragment) runs in the
# audio service, which loads it (createIBluetoothAudioProviderFactory), and the
# Bluetooth stack opens its A2DP and hearing aid sessions there. A2DP is
# offloaded to the DSP as in stock: PAL (btaudio_offload_if) drives the A2DP
# session through libbluetooth_audio_session, which on Android 17 forwards it
# to the AIDL provider (HidlToAidlMiddleware), so it is built from source
# instead of the stock HIDL-only copy. audio.bluetooth.default is the
# "bluetooth" module of the audio policy (hearing aids). 64-bit like the audio
# service.
PRODUCT_PACKAGES += \
    android.hardware.bluetooth.audio-impl:64 \
    audio.bluetooth.default:64 \
    libbluetooth_audio_session:64

# Boot control: the Qualcomm AIDL boot control HAL, built from
# hardware/qcom-caf/bootctrl (LineageOS lineage-24.0-caf): A/B slots in the
# GPT attributes and the UFS boot LUN (ufs-bsg), in Android (update_engine)
# and in recovery (ADB sideload through update_engine_sideload, fastbootd
# set_active). Each service carries its rc and VINTF fragment.
PRODUCT_SOONG_NAMESPACES += \
    hardware/qcom-caf/bootctrl
PRODUCT_PACKAGES += \
    android.hardware.boot-service.qti \
    android.hardware.boot-service.qti.recovery

# Sensors: the stock service is the AOSP default multihal (HalProxy), built
# here with its rc and VINTF fragment; it loads the stock sub-HALs of
# /vendor/etc/sensors/hals.conf. It keeps the stock socket of the
# ultrasound proximity sensor (rootdir/etc/init).
PRODUCT_PACKAGES += \
    android.hardware.sensors@2.1-service.multihal
PRODUCT_COPY_FILES += \
    device/xiaomi/sm8450-common/rootdir/etc/init/android.hardware.sensors@2.1-service-multihal_sm8450.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/android.hardware.sensors@2.1-service-multihal_sm8450.rc

# Symbolic links of the stock vendor: the remote file system (rfs) of the
# DSPs and the modem, and the WLAN configuration the qca_cld3 driver loads
# (rootdir/Android.bp). The firmware mount points come from rootdir/Android.mk.
PRODUCT_PACKAGES += \
    sm8450_vendor_symlinks

# Recovery: the init script and firmware fstab of the stock OS3.0.8.0
# recovery (USB controller in peripheral mode for adb and fastbootd, modem
# firmware partition and ADSP start for the battery status, backlight).
PRODUCT_COPY_FILES += \
    device/xiaomi/sm8450-common/rootdir/etc/init.recovery.qcom.rc:$(TARGET_COPY_OUT_RECOVERY)/root/init.recovery.qcom.rc \
    device/xiaomi/sm8450-common/rootdir/etc/charger_fstab.qti:$(TARGET_COPY_OUT_RECOVERY)/root/vendor/etc/charger_fstab.qti

# fastbootd in recovery: the AOSP fastboot HAL for recovery (stock uses the
# AOSP mock HAL, android.hardware.fastboot@1.1-impl-mock).
PRODUCT_PACKAGES += \
    android.hardware.fastboot-service.example_recovery

# Bring-up log on /metadata, readable in recovery, with snapshots of a boot
# that hangs, per slot, readable from the other slot (userdebug and eng only;
# see BoardConfigCommon.mk for the reboot target of fatal init errors).
ifneq ($(TARGET_BUILD_VARIANT),user)
PRODUCT_COPY_FILES += \
    device/xiaomi/sm8450-common/rootdir/etc/init/debug/pe_bootlog.rc:$(TARGET_COPY_OUT_SYSTEM_EXT)/etc/init/pe_bootlog.rc \
    device/xiaomi/sm8450-common/rootdir/bin/pe_bootlog_hang.sh:$(TARGET_COPY_OUT_SYSTEM_EXT)/bin/pe_bootlog_hang.sh
endif

# Xiaomi mondrian uses dynamic partitions and A/B. The board-level EROFS
# selections live in BoardConfigCommon.mk, not in a disabled boot-only fragment.
PRODUCT_USE_DYNAMIC_PARTITIONS := true

# Native Android OTA/fastboot infrastructure. Vendor HAL integration follows
# separately after matching binary firmware and AVB verification.
PRODUCT_PACKAGES += \
    fastbootd \
    update_engine \
    update_engine_sideload \
    update_verifier \
    otapreopt_script

# OTA post-install must understand the actual filesystem used by the product.
AB_OTA_POSTINSTALL_CONFIG += \
    RUN_POSTINSTALL_system=true \
    POSTINSTALL_PATH_system=system/bin/otapreopt_script \
    FILESYSTEM_TYPE_system=erofs \
    POSTINSTALL_OPTIONAL_system=true

# Vendor checkpoint_gc and vendor-side OTA post-install are intentionally
# deferred until the matching AOSP17 vold/vendor implementation is available.
# No legacy vendor/lineage, FM radio, unofficial HAL or test signing keys.
