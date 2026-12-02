/*
 * Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
 * SPDX-License-Identifier: BSD-3-Clause-Clear
 *
 * Qualcomm health AIDL service (vendor/qcom-opensource/healthd-ext, aidl/main.cpp,
 * tag LA.VENDOR.16.2.9.r1-06100-WAIPIO.QSSI17.0 on CodeLinaro).
 *
 * PixelExperience-Reborn: the only change from Qualcomm is how the SoC id is
 * read. Qualcomm calls get_soc_info() of the closed libsoc_helper, whose header
 * is not published; this reads the same value from the kernel ABI
 * /sys/devices/soc0/soc_id. Unused locals are dropped and fd is initialized
 * (-Wall -Werror); ChargerUtils.h is included only with the charger UI, as in
 * the AOSP example (the recovery variant has none).
 */

#define LOG_TAG "android.hardware.health-service.qti"

#include <stdio.h>
#include <string.h>
#include <unistd.h>

#include <android-base/logging.h>
#include <android/binder_interface_utils.h>
#include <cutils/klog.h>
#include <cutils/properties.h>
#include <health/utils.h>
#include <health-impl/Health.h>

// The recovery variant has no charger UI (CHARGER_FORCE_NO_UI=1 from
// libhealth_aidl_charger_defaults) and so no charger headers, as in the AOSP
// example service.
#ifndef CHARGER_FORCE_NO_UI
#define CHARGER_FORCE_NO_UI 0
#endif

#if !CHARGER_FORCE_NO_UI
#include <health-impl/ChargerUtils.h>
#endif

#define ARRAY_SIZE(x)     (sizeof(x) / sizeof((x)[0]))

typedef enum soc_id {
        MSM_NEO_LA = 554,
        MSM_NEO_LE = 525,
        MSM_NEO_LA_V2 = 579,
        MSM_SERAPH = 673,
        MSM_SERAPHP = 672,
        MSM_RB3_GEN2_SDM5430 = 575,
        MSM_RB3_GEN2_SM6490 = 498,
}soc_id_t;

static const enum soc_id target_no_psy[] = {
        MSM_NEO_LA,
        MSM_NEO_LE,
        MSM_NEO_LA_V2,
        MSM_SERAPH,
        MSM_SERAPHP,
        MSM_RB3_GEN2_SDM5430,
        MSM_RB3_GEN2_SM6490,
};

using aidl::android::hardware::health::HalHealthLoop;
using aidl::android::hardware::health::Health;

#if !CHARGER_FORCE_NO_UI
using aidl::android::hardware::health::charger::ChargerCallback;
using aidl::android::hardware::health::charger::ChargerModeMain;
namespace aidl::android::hardware::health {
class ChargerCallbackImpl : public ChargerCallback {
  public:
    ChargerCallbackImpl(const std::shared_ptr<Health>& service) : ChargerCallback(service) {}
    bool ChargerEnableSuspend() override { return true; }
};
} //namespace aidl::android::hardware::health
#endif

static constexpr const char* gInstanceName = "default";
static constexpr std::string_view gChargerArg{"--charger"};

static constexpr std::array<std::string_view, 3> ucsiPSYNames = {
        "ucsi-source-psy-soc:qcom,pmic_glink:qcom,ucsi1",
        "ucsi-source-psy-soc:qcom,pmic_glink:qcom,ucsi2",
        "ucsi-source-psy-soc:pmic-glink:ucsi-glink1"
};

#define RETRY_COUNT    100

/* SoC id of the running chip, as libsoc_helper reports it in msm_cpu. */
static int read_soc_id(void)
{
    int id = -1;
    FILE *fp = fopen("/sys/devices/soc0/soc_id", "re");

    if (fp != NULL) {
        if (fscanf(fp, "%d", &id) != 1)
            id = -1;
        fclose(fp);
    }
    return id;
}

/*
 * PixelExperience-Reborn: the USB power supply of the same driver is registered
 * after the battery. BatteryMonitor builds its list of chargers once, so a
 * supply that is not there yet is never reported: dumpsys battery then shows
 * "USB powered: false" while the phone charges, and the status bar shows no
 * charging icon. Wait (up to 10 s) for usb/online as well. Not fatal: a device
 * without it just continues.
 */
static void wait_for_usb_psy(void)
{
    for (int i = 0; i < RETRY_COUNT; i++) {
        if (access("/sys/class/power_supply/usb/online", R_OK) == 0) {
            KLOG_INFO(LOG_TAG, "usb power supply found after %d retries\n", i);
            return;
        }
        usleep(100000);
    }
    KLOG_WARNING(LOG_TAG, "usb power supply not found, charger may not be reported\n");
}

/*
 * The battery power supply of the Qualcomm charger driver (pmic_glink) is
 * registered only when the ADSP is up, which is after init starts the HAL
 * class. BatteryMonitor scans for batteries once, at construction, so wait
 * here (up to 10 s) until battery/capacity is readable.
 */
void qti_healthd_board_init(struct healthd_config *hc)
{
    int fd = -1;
    unsigned char retries = RETRY_COUNT;
    int ret = 0;
    unsigned char buf;
    char soc_name[PROPERTY_VALUE_MAX];
    int soc_id_prop = 0;
    bool is_no_batt_psy;

    hc->ignorePowerSupplyNames.push_back(android::String8(ucsiPSYNames[0]));
    hc->ignorePowerSupplyNames.push_back(android::String8(ucsiPSYNames[1]));
    hc->ignorePowerSupplyNames.push_back(android::String8(ucsiPSYNames[2]));

    is_no_batt_psy = property_get_bool("persist.vendor.hal_health.no_batt_psy", false);

    soc_id_prop = read_soc_id();
    property_get("ro.vendor.qti.soc_name", soc_name, "");

    if (!is_no_batt_psy) {
        if (strncmp(soc_name, "pikachu", PROPERTY_VALUE_MAX) == 0 ||
            strncmp(soc_name, "pikachup", PROPERTY_VALUE_MAX) == 0) {
            KLOG_INFO(LOG_TAG, "no support for batt_psy for pikachu/pikachup soc_name\n");
            return;
       }

        for (size_t idx = 0; idx < ARRAY_SIZE(target_no_psy); idx++) {
             if(soc_id_prop == target_no_psy[idx]) {
                KLOG_INFO(LOG_TAG, "no support for batt_psy with socid:%d \n",soc_id_prop);
                return;
           }
        }
    } else {
        KLOG_INFO(LOG_TAG, "no support for batt_psy\n");
        return;
    }

retry:
    if (!retries) {
        KLOG_ERROR(LOG_TAG, "Cannot open battery/capacity, fd=%d\n", fd);
        return;
    }

    fd = open("/sys/class/power_supply/battery/capacity", 0440);
    if (fd >= 0) {
        KLOG_INFO(LOG_TAG, "opened battery/capacity after %d retries\n", RETRY_COUNT - retries);
        while (retries) {
            ret = read(fd, &buf, 1);
            if(ret >= 0) {
                KLOG_INFO(LOG_TAG, "Read Batt Capacity after %d retries ret : %d\n", RETRY_COUNT - retries, ret);
                close(fd);
                wait_for_usb_psy();
                return;
            }

            retries--;
            usleep(100000);
        }

        KLOG_ERROR(LOG_TAG, "Failed to read Battery Capacity ret=%d\n", ret);
        close(fd);
        return;
    }

    retries--;
    usleep(100000);
    goto retry;
}

int main(int argc, char** argv) {
#ifdef __ANDROID_RECOVERY__
    android::base::InitLogging(argv, android::base::KernelLogger);
#endif
    auto config = std::make_unique<healthd_config>();
    ::android::hardware::health::InitHealthdConfig(config.get());
    qti_healthd_board_init(config.get());
    auto binder = ndk::SharedRefBase::make<Health>(gInstanceName, std::move(config));

    if (argc >= 2 && argv[1] == gChargerArg) {
#if !CHARGER_FORCE_NO_UI
        KLOG_INFO(LOG_TAG, "Starting charger mode with UI.");
        auto charger_callback = std::make_shared<aidl::android::hardware::health::ChargerCallbackImpl>(binder);
        return ChargerModeMain(binder, charger_callback);
#endif
        KLOG_INFO(LOG_TAG, "Starting charger mode without UI.");
    } else {
        KLOG_INFO(LOG_TAG, "Starting health HAL.");
    }

    auto hal_health_loop = std::make_shared<HalHealthLoop>(binder, binder);
    return hal_health_loop->StartLoop();
}
