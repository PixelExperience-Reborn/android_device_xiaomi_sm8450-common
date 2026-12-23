/*
 * Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
 * SPDX-License-Identifier: BSD-3-Clause-Clear
 *
 * Qualcomm health AIDL service (vendor/qcom-opensource/healthd-ext, aidl/main.cpp,
 * tag LA.VENDOR.16.2.9.r1-06100-WAIPIO.QSSI17.0 on CodeLinaro).
 *
 * PixelExperience-Reborn changes from Qualcomm: the SoC id is read from the
 * kernel ABI /sys/devices/soc0/soc_id instead of get_soc_info() of the closed
 * libsoc_helper, whose header is not published; the HAL also waits for the usb
 * power supply at start (wait_for_usb_psy) and reports it while it is online
 * with an unknown type (QtiHealth, below), and rides out the drop of a charger
 * right after it is plugged in (charger_hold.h), and reports the charge counter
 * in uAh and the battery current with Android's sign (battery_units.h). Unused
 * locals are dropped and fd is initialized (-Wall -Werror); ChargerUtils.h is
 * included only with the charger UI, as in the AOSP example (the recovery
 * variant has none).
 */

#define LOG_TAG "android.hardware.health-service.qti"

#include <stdio.h>
#include <string.h>
#include <sys/timerfd.h>
#include <unistd.h>

#include <algorithm>
#include <array>
#include <chrono>
#include <mutex>
#include <optional>
#include <string>
#include <string_view>

#include <android-base/chrono_utils.h>
#include <android-base/file.h>
#include <android-base/logging.h>
#include <android-base/parseint.h>
#include <android-base/strings.h>
#include <android-base/unique_fd.h>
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

#include "battery_units.h"
#include "charge_time.h"
#include "charger_hold.h"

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

namespace aidl::android::hardware::health {
/*
 * PixelExperience-Reborn: the charger driver of the stock kernel
 * (qti_battery_charger_main_m81.ko of OS3.0.8.0) reports its usb power supply
 * as "Unknown" while it knows no adapter type: from probe on a phone booted
 * without a charger, and for a moment after a charger is plugged in. Xiaomi
 * changed this from Qualcomm's "USB". BatteryMonitor builds its list of
 * chargers once, when the HAL starts, and leaves supplies of unknown type out,
 * so for such a session Android never saw a charger: no charging icon, no lock
 * screen indication or animation and no charging sound, while the battery
 * charged. When BatteryMonitor reports no charger and the usb supply is online,
 * report it here as BatteryMonitor reports a charger it knows: AC for the
 * adapter types it takes as AC, USB otherwise, with the maximum current and
 * voltage of the supply.
 *
 * Right after a plug-in the same driver reports the supply online for 30-45 ms,
 * then offline for about a second, then online for good (battery history of
 * a bugreport: +plugged, -plugged 29 ms later, +plugged 990 ms later), and
 * Android played the charging sound and vibration twice. Such a drop is ridden
 * out here (charger_hold.h): the charger is reported as it was last for up to
 * two seconds, and a timer in the health loop reads the chargers again when
 * that ends, so a charger removed in that time is still reported removed.
 * Everything here runs on the health loop thread, binder calls included
 * (Health polls binder from the loop); the locks only guard that assumption.
 *
 * The same driver reports the charge counter in mAh and the battery current
 * with the sign reversed from Android's (battery_units.h). Both are put right
 * in every report and in the single property reads of BatteryManager, which
 * Health answers from sysfs without a report. Its time to full is in minutes,
 * read by Android as seconds: the unit is told from the charge left and the
 * current, and the time reported in seconds (charge_time.h).
 */
class QtiHealth : public Health {
  public:
    using Health::Health;

    void OnInit(HalHealthLoop* hal_health_loop, struct healthd_config* config) override;

    ndk::ScopedAStatus getChargeCounterUah(int32_t* out) override;
    ndk::ScopedAStatus getCurrentNowMicroamps(int32_t* out) override;
    ndk::ScopedAStatus getCurrentAverageMicroamps(int32_t* out) override;

  protected:
    void UpdateHealthInfo(HealthInfo* health_info) override;

  private:
    // The charger fields of a report, reported again while a drop is ridden out.
    struct ChargerReport {
        bool ac_online = false;
        bool usb_online = false;
        bool wireless_online = false;
        bool dock_online = false;
        int32_t max_current_ua = 0;
        int32_t max_voltage_uv = 0;
        BatteryStatus status{};
        BatteryChargingState charging_state{};
    };

    void ReportUntypedUsbCharger(HealthInfo* health_info);
    void RideOutChargerDrop(HealthInfo* health_info);
    void NormalizeBatteryUnits(HealthInfo* health_info);
    void RecheckEvent();

    std::mutex hold_lock_;
    pe::health::ChargerHold hold_;
    ChargerReport last_charger_;
    ::android::base::unique_fd recheck_fd_;

    std::mutex units_lock_;
    pe::health::ChargeCounter charge_counter_;
    pe::health::CurrentSign current_sign_;
    pe::health::TimeToFull time_to_full_;
};
} // namespace aidl::android::hardware::health

static constexpr char kUsbPsyPath[] = "/sys/class/power_supply/usb/";
/* BatteryMonitor's DEFAULT_VBUS_VOLTAGE, for a supply without voltage_max. */
static constexpr int kDefaultVbusMicrovolts = 5000000;
/* The power supply types BatteryMonitor reports as AC (readRawPowerSupplyType). */
static constexpr std::array<std::string_view, 8> kAcSupplyTypes = {
        "UPS", "Mains", "USB_DCP", "USB_HVDCP", "USB_CDP", "USB_ACA", "USB_C", "USB_PD",
};

static std::optional<std::string> read_usb_psy(const char* name)
{
    std::string buf;

    if (!android::base::ReadFileToString(std::string(kUsbPsyPath) + name, &buf))
        return std::nullopt;
    return android::base::Trim(buf);
}

static std::optional<int> read_usb_psy_int(const char* name)
{
    int value;
    auto buf = read_usb_psy(name);

    if (!buf || !android::base::ParseInt(*buf, &value))
        return std::nullopt;
    return value;
}

static bool any_charger_online(const aidl::android::hardware::health::HealthInfo& info)
{
    return info.chargerAcOnline || info.chargerUsbOnline || info.chargerWirelessOnline ||
           info.chargerDockOnline;
}

void aidl::android::hardware::health::QtiHealth::UpdateHealthInfo(HealthInfo* health_info)
{
    ReportUntypedUsbCharger(health_info);
    RideOutChargerDrop(health_info);
    // After the charger fields are final: the sign of the current is learned
    // only from a report with no charger online.
    NormalizeBatteryUnits(health_info);
}

void aidl::android::hardware::health::QtiHealth::NormalizeBatteryUnits(HealthInfo* health_info)
{
    int32_t full_uah = health_info->batteryFullChargeUah > 0
                               ? health_info->batteryFullChargeUah
                               : health_info->batteryFullChargeDesignCapacityUah;

    std::lock_guard<std::mutex> lock(units_lock_);
    health_info->batteryChargeCounterUah = charge_counter_.Uah(
            health_info->batteryChargeCounterUah, health_info->batteryLevel, full_uah);
    health_info->batteryCurrentMicroamps = current_sign_.Learn(
            health_info->batteryCurrentMicroamps, any_charger_online(*health_info),
            health_info->batteryStatus == BatteryStatus::CHARGING);
    health_info->batteryCurrentAverageMicroamps =
            current_sign_.Apply(health_info->batteryCurrentAverageMicroamps);
    // With the charge counter in uAh and the current with Android's sign.
    health_info->batteryChargeTimeToFullNowSeconds = time_to_full_.Seconds(
            health_info->batteryChargeTimeToFullNowSeconds,
            health_info->batteryStatus == BatteryStatus::CHARGING, health_info->batteryLevel,
            health_info->batteryCurrentMicroamps, health_info->batteryChargeCounterUah, full_uah);
}

ndk::ScopedAStatus aidl::android::hardware::health::QtiHealth::getChargeCounterUah(int32_t* out)
{
    auto res = Health::getChargeCounterUah(out);
    if (!res.isOk())
        return res;

    int32_t level = -1;
    if (!Health::getCapacity(&level).isOk())
        level = -1;
    int32_t full_uah = getFullChargeUah();
    if (full_uah <= 0)
        full_uah = getFullChargeDesignCapacityUah();

    std::lock_guard<std::mutex> lock(units_lock_);
    *out = charge_counter_.Uah(*out, level, full_uah);
    return res;
}

ndk::ScopedAStatus aidl::android::hardware::health::QtiHealth::getCurrentNowMicroamps(int32_t* out)
{
    auto res = Health::getCurrentNowMicroamps(out);
    if (res.isOk()) {
        std::lock_guard<std::mutex> lock(units_lock_);
        *out = current_sign_.Apply(*out);
    }
    return res;
}

ndk::ScopedAStatus aidl::android::hardware::health::QtiHealth::getCurrentAverageMicroamps(
        int32_t* out)
{
    auto res = Health::getCurrentAverageMicroamps(out);
    if (res.isOk()) {
        std::lock_guard<std::mutex> lock(units_lock_);
        *out = current_sign_.Apply(*out);
    }
    return res;
}

void aidl::android::hardware::health::QtiHealth::ReportUntypedUsbCharger(HealthInfo* health_info)
{
    if (any_charger_online(*health_info))
        return;
    if (read_usb_psy_int("online").value_or(0) != 1)
        return;

    std::string type = read_usb_psy("type").value_or("");
    if (std::find(kAcSupplyTypes.begin(), kAcSupplyTypes.end(), type) != kAcSupplyTypes.end())
        health_info->chargerAcOnline = true;
    else
        health_info->chargerUsbOnline = true;
    health_info->maxChargingCurrentMicroamps = read_usb_psy_int("current_max").value_or(0);
    health_info->maxChargingVoltageMicrovolts =
            read_usb_psy_int("voltage_max").value_or(kDefaultVbusMicrovolts);
}

void aidl::android::hardware::health::QtiHealth::OnInit(HalHealthLoop* hal_health_loop,
                                                        struct healthd_config* config)
{
    Health::OnInit(hal_health_loop, config);

    // CLOCK_BOOTTIME_ALARM, as the wake alarm of the health loop: the end of a
    // hold is read even if the phone suspends meanwhile.
    recheck_fd_.reset(timerfd_create(CLOCK_BOOTTIME_ALARM, TFD_NONBLOCK | TFD_CLOEXEC));
    if (recheck_fd_ == -1) {
        PLOG(ERROR) << "charger hold: timerfd_create failed, drops are not ridden out";
        return;
    }
    std::shared_ptr<QtiHealth> thiz = ref<QtiHealth>();
    auto recheck_event = [thiz](auto*, uint32_t) { thiz->RecheckEvent(); };
    if (hal_health_loop->RegisterEvent(recheck_fd_, recheck_event, EVENT_WAKEUP_FD) != 0) {
        LOG(ERROR) << "charger hold: timer registration failed, drops are not ridden out";
        recheck_fd_.reset();
    }
}

void aidl::android::hardware::health::QtiHealth::RecheckEvent()
{
    uint64_t expirations;

    if (read(recheck_fd_, &expirations, sizeof(expirations)) == -1)
        return;
    // Reads the chargers again (UpdateHealthInfo) and notifies the framework.
    if (auto res = update(); !res.isOk())
        LOG(WARNING) << "charger hold: update failed: " << res.getDescription();
}

void aidl::android::hardware::health::QtiHealth::RideOutChargerDrop(HealthInfo* health_info)
{
    if (recheck_fd_ == -1)
        return;

    std::lock_guard<std::mutex> lock(hold_lock_);
    bool online = any_charger_online(*health_info);
    bool was_holding = hold_.holding();
    auto decision = hold_.Update(::android::base::boot_clock::now().time_since_epoch(), online);

    if (decision.recheck_in) {
        struct itimerspec spec = {};
        // A zero it_value disarms the timer.
        auto ns = std::max(*decision.recheck_in, pe::health::ChargerHold::Time(1)).count();
        spec.it_value.tv_sec = ns / 1000000000;
        spec.it_value.tv_nsec = ns % 1000000000;
        if (timerfd_settime(recheck_fd_, 0, &spec, nullptr) == -1)
            PLOG(ERROR) << "charger hold: timerfd_settime failed";
    }
    if (decision.hold) {
        if (!was_holding)
            LOG(INFO) << "charger hold: charger dropped right after plug-in, kept for up to "
                      << std::chrono::duration_cast<std::chrono::milliseconds>(
                                 pe::health::ChargerHold::kHold).count() << " ms";
        health_info->chargerAcOnline = last_charger_.ac_online;
        health_info->chargerUsbOnline = last_charger_.usb_online;
        health_info->chargerWirelessOnline = last_charger_.wireless_online;
        health_info->chargerDockOnline = last_charger_.dock_online;
        health_info->maxChargingCurrentMicroamps = last_charger_.max_current_ua;
        health_info->maxChargingVoltageMicrovolts = last_charger_.max_voltage_uv;
        health_info->batteryStatus = last_charger_.status;
        health_info->chargingState = last_charger_.charging_state;
        return;
    }
    if (was_holding)
        LOG(INFO) << "charger hold: ended, charger " << (online ? "back" : "removed");
    if (online) {
        last_charger_.ac_online = health_info->chargerAcOnline;
        last_charger_.usb_online = health_info->chargerUsbOnline;
        last_charger_.wireless_online = health_info->chargerWirelessOnline;
        last_charger_.dock_online = health_info->chargerDockOnline;
        last_charger_.max_current_ua = health_info->maxChargingCurrentMicroamps;
        last_charger_.max_voltage_uv = health_info->maxChargingVoltageMicrovolts;
        last_charger_.status = health_info->batteryStatus;
        last_charger_.charging_state = health_info->chargingState;
    }
}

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
    auto binder = ndk::SharedRefBase::make<aidl::android::hardware::health::QtiHealth>(
            gInstanceName, std::move(config));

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
