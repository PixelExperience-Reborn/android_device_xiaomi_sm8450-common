/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <cstdint>
#include <initializer_list>
#include <optional>

namespace pe::health {

/*
 * battery/time_to_full_now of the stock charger driver is the time-to-full
 * estimate of the battery manager on the ADSP, and 65535 while it has none
 * (65535 on battery in a bugreport of 22.12). Android reads the value as
 * seconds (BatteryMonitor, batteryChargeTimeToFullNowSeconds), and battery
 * stats hands it as it is to Settings and to the lock screen. While charging
 * fast they showed "1 min to full" at 21 % and "0 min" at 38 %: no current the
 * battery draws fills the charge left in that time. Read as minutes, the
 * values are what the charge left and the current allow.
 *
 * The unit is told from the physics rather than assumed. Filling the charge
 * left, Q, at the current I takes at least about Q / I, because the current
 * only falls as the battery fills, and not many times more. Of the value read
 * as seconds and read as minutes, the one within [kLowRatio, kHighRatio] of
 * Q / I is taken. The two readings are 60 times apart, so at most one fits.
 * kVotes reports that agree, with none in between for the other unit, decide
 * the unit for the session. Until then, and for a value with no estimate (0,
 * 65535, more than a day), the time is reported unsupported (-1), and battery
 * stats estimates it from how fast the level has been rising.
 */
class TimeToFull {
  public:
    static constexpr int64_t kUnsupported = -1;
    static constexpr int64_t kNoEstimate = 65535;
    static constexpr int64_t kMaxSeconds = 24 * 3600;
    static constexpr int32_t kMinCurrentUa = 500000;
    static constexpr int32_t kMinLevel = 5;
    static constexpr int32_t kMaxLevel = 95;
    static constexpr double kLowRatio = 0.5;
    static constexpr double kHighRatio = 12.0;
    static constexpr int kVotes = 3;

    /*
     * The time to full in seconds, from the driver's value and the report it
     * came in: level in percent, the charge counter and the full charge in uAh,
     * the current in uA with Android's sign (into the battery is positive).
     */
    int64_t Seconds(int64_t raw, bool charging, int32_t level, int32_t current_ua,
                    int32_t charge_uah, int32_t full_uah) {
        if (!charging || raw <= 0 || raw >= kNoEstimate)
            return kUnsupported;
        if (!unit_)
            Vote(raw, level, current_ua, charge_uah, full_uah);
        if (!unit_)
            return kUnsupported;
        const int64_t seconds = raw * *unit_;
        return seconds <= kMaxSeconds ? seconds : kUnsupported;
    }

    /* Seconds per unit of the driver's value, once decided. */
    std::optional<int64_t> unit() const { return unit_; }

  private:
    void Vote(int64_t raw, int32_t level, int32_t current_ua, int32_t charge_uah,
              int32_t full_uah) {
        if (level < kMinLevel || level > kMaxLevel || current_ua < kMinCurrentUa ||
            full_uah <= 0 || charge_uah <= 0 || charge_uah >= full_uah)
            return;
        /* The least time the charge left takes at this current, in seconds. */
        const double least = static_cast<double>(full_uah - charge_uah) * 3600.0 / current_ua;
        int64_t unit = 0;
        for (int64_t candidate : {int64_t{1}, int64_t{60}}) {
            const double ratio = static_cast<double>(raw) * candidate / least;
            if (ratio >= kLowRatio && ratio <= kHighRatio)
                unit = candidate;
        }
        if (unit == 0)
            return;
        if (unit != candidate_) {
            candidate_ = unit;
            votes_ = 0;
        }
        if (++votes_ >= kVotes)
            unit_ = unit;
    }

    std::optional<int64_t> unit_;
    int64_t candidate_ = 0;
    int votes_ = 0;
};

}  // namespace pe::health
