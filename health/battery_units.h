/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <cstdint>
#include <cstdlib>
#include <limits>
#include <optional>

namespace pe::health {

/*
 * The charger driver of the stock kernel (qti_battery_charger_main_m81.ko of
 * OS3.0.8.0) reports battery/charge_counter in mAh, while charge_full and
 * charge_full_design are in uAh, as the power supply ABI and the health HAL
 * want all three. A system_server heap dump of 15.12 holds charge counter 1616
 * at level 63 with full charge 2644000 uAh: about 1.6 Ah, reported as 1.6 mAh.
 * Android passed that on to BatteryManager (BATTERY_PROPERTY_CHARGE_COUNTER)
 * and to battery stats.
 *
 * The unit is told from the value itself: the charge counter should be about
 * level percent of the full charge, and of the value read as uAh and the value
 * read as mAh the closer one is taken. It is decided at a level of at least
 * kLearnLevel percent, where the two readings are far apart, and kept for the
 * session; until then each value is decided on its own. A driver that reports
 * uAh is left as it is.
 */
class ChargeCounter {
  public:
    static constexpr int32_t kLearnLevel = 5;

    int32_t Uah(int32_t raw, int32_t level, int32_t full_uah) {
        if (raw <= 0)
            return raw;
        std::optional<bool> mah = mah_;
        if (level >= 0 && level <= 100 && full_uah > 0) {
            const int64_t expected = int64_t{full_uah} * level / 100;
            const bool closer_as_mah = std::llabs(int64_t{raw} * 1000 - expected) <
                                       std::llabs(int64_t{raw} - expected);
            if (level >= kLearnLevel)
                mah_ = mah = closer_as_mah;
            else if (!mah)
                mah = closer_as_mah;
        }
        return Scale(raw, mah.value_or(false));
    }

  private:
    static int32_t Scale(int32_t raw, bool mah) {
        if (!mah || int64_t{raw} * 1000 > std::numeric_limits<int32_t>::max())
            return raw;
        return raw * 1000;
    }

    std::optional<bool> mah_;
};

/*
 * The same driver reports battery/current_now with the sign reversed from
 * Android's, which takes current into the battery as positive: the heap dump
 * holds +424000 uA while the phone discharged with no charger, and the kernel
 * log of the health HAL shows only positive values on battery.
 *
 * The sign of the driver is learned from a report with no charger online,
 * where the current can only flow out of the battery, and that report is
 * authoritative for the session. Until there is one (a phone booted on a
 * charger), a charging report gives a provisional sign: current flows in. A
 * driver with Android's sign is left as it is.
 */
class CurrentSign {
  public:
    int32_t Learn(int32_t ua, bool charger_online, bool charging) {
        if (ua != 0) {
            if (!charger_online) {
                reversed_ = ua > 0;
                sure_ = true;
            } else if (charging && !sure_) {
                reversed_ = ua < 0;
            }
        }
        return Apply(ua);
    }

    int32_t Apply(int32_t ua) const {
        if (!reversed_ || ua == std::numeric_limits<int32_t>::min())
            return ua;
        return -ua;
    }

  private:
    bool reversed_ = false;
    bool sure_ = false;
};

}  // namespace pe::health
