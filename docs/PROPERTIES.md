# System properties of the SM8450/SM8475 platform

The `.prop` files are copied as they are, comments included, into the
`build.prop` of their partition, so they hold only one-line section headers.
The reasons for the values are here.

| File | Partition | Source |
| --- | --- | --- |
| `vendor.prop` | vendor | stock OS3.0.8.0.VMNCNXM `vendor/build.prop` |
| `odm.prop` | odm | stock `odm/etc/build.prop` |
| `product.prop` | product | stock `product/etc/build.prop`, `system_ext/etc/build.prop` and system `build.prop` |

Devices append their own `vendor.prop` and `product.prop`. Keys are sorted in
each section and appear in one file only.

## vendor.prop

Only what the components this build ships (the stock Qualcomm and Xiaomi
vendor files of `proprietary-files.txt`) and AOSP read. Left out: values the
build system generates (build, product, board, bionic, VNDK), MIUI features and
their services (display feature, MiSound, Dolby, karaoke, haptic effects,
charging policy, roaming default), video VPP/FRC, FM radio and the MIUI GPU
driver package.

vendor_init loads the file, so a key is set only if vendor_init may set its
label. Left out for that reason, as they were not set on stock either: keys
outside the vendor namespace (`audio.sys.*`, `persist.audio.*`,
`ro.qc.sdk.audio.*`, `ro.mediaserver.64b.enable`: default_prop and audio_prop,
which no vendor file reads), `ro.vendor.media_performance_class` (set only by
the Qualcomm init shell) and `persist.vendor.bt.a2dp_offload_cap` of the old
btconfigstore 1.0 (the 2.0 one shipped reads
`persist.vendor.qcom.bluetooth.a2dp_offload_cap`).

- `ro.vendor.display.hwc_thermal_dimming=false`: with `true`,
  `HWPeripheralDRM::SetPanelBrightness` sends every level above 0 to
  `HWBacklightThermal`, which writes only
  `/sys/class/mi_display/disp-DSI-0/brightness_clone`. msm_drm stores that value
  and nothing applies it to the panel without the MIUI framework, so the screen
  stayed black after unlocking (0 still goes to `panel0-backlight`).
- `persist.vendor.display.miui.composer_boost=4-7`: the stock composer
  (`vendor.qti.hardware.display.composer-service`) pins its threads to CPUs
  4-7, the A710 and X2 cores of SM8475, so composition never waits behind work
  on the A510 cores. The stock OS sets it in its product partition.
- `persist.dbg.volte_avail_ovr`, `vt_avail_ovr`, `wfc_avail_ovr`: IMS features
  are offered for every carrier; the modem (the carrier's MBN) and
  CarrierConfig decide whether IMS registers.
- `ro.vendor.miui.build.region=cn`: the Xiaomi QCRIL extension of the stock
  radio stack reads it, and the modem is the China one.
- `persist.vendor.cne.feature=1`: netmgrd (mobile data) and CNE (Wi-Fi quality
  for Wi-Fi calling), which stock sets in the system `build.prop`. Not the
  concurrent `persist.vendor.data.mode` of stock: in that mode
  `init.class_main.sh` starts QTI and ADPL, which serve the rmnet and DPL USB
  functions this tree leaves out (`init.qcom.usb.rc`), and QTI, without
  `/dev/rmnet_ctrl`, exited every 10 seconds and was restarted.
- `persist.vendor.dpm.vndr.*`: vendor.dpmd and dpmQmiMgr start on these (their
  stock `.rc` files). Feature 1 is fast dormancy only (bit 8, TCM, off as on
  stock). dpmserviceapp serves the vendor daemon when `vndr.feature` is not 0.
- `ro.com.android.prov_mobiledata=true`: until setup is finished
  (`DEVICE_PROVISIONED` is 0) the Android 17 DataSettingsManager enables mobile
  data only if `DEVICE_PROVISIONING_MOBILE_DATA_ENABLED` is set, whose default
  is this property (false when unset). Without it the setup wizard had no
  internet without Wi-Fi.
- `bluetooth.profile.asha.central.enabled`: here and not in `product.prop`,
  as in the stock vendor.

## odm.prop

- `ro.vendor.qti.va_odm.support=1`: Qualcomm value-adds on odm, as stock.

## product.prop

Bluetooth profiles of the stock product and system_ext. The Android 17
Bluetooth stack (com.android.bt) starts a profile only when its
`bluetooth.profile.*.enabled` property is true
(`BluetoothProperties.isProfile*Enabled().orElse(false)`, only GATT defaults to
on): without them A2DP, HFP and AVRCP are off and headphones neither play media
nor take calls. LE Audio is off, as on stock.

- `audio.offload.min.duration.secs=30`: AudioPolicyManager offloads a track
  (decoding and playback on the audio DSP, the CPU asleep between buffers) only
  when it is at least this long; without the property the limit is
  `OFFLOAD_DEFAULT_MIN_DURATION_SECS`, 60 seconds. The stock product
  `build.prop` sets 30.
- `media.stagefright.thumbnail.prefer_hw_codecs=true`: the frames and images
  that StagefrightMetadataRetriever extracts (video thumbnails, HEIC photos of
  the camera in galleries and file pickers) are decoded with the hardware
  decoders first; without it the software ones come first
  (`MediaCodecList::kPreferSoftwareCodecs`), which are slower and keep the CPU
  busy, above all on 4K HEVC. As the stock system `build.prop`.
