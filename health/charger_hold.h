/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <chrono>
#include <optional>

namespace pe::health {

/*
 * Rides out the drop of a charger right after it is plugged in.
 *
 * With a charger plugged in, the stock charger driver reports its usb supply
 * online for 30-45 ms, then offline for about one second while the adapter
 * negotiates, then online for good. Android took that for two plug-ins and
 * played the charging sound and vibration twice. A charger that goes away
 * within kSettle of coming online is still reported, as it was last, for up to
 * kHold: when it comes back in that time Android sees no change at all. When
 * it does not, its removal is reported kHold late; the caller reads the
 * chargers again when Update() asks for it, since no uevent may come then.
 *
 * Times are durations since one fixed point (CLOCK_BOOTTIME in the HAL).
 */
class ChargerHold {
  public:
    using Time = std::chrono::nanoseconds;

    static constexpr Time kSettle = std::chrono::milliseconds(1500);
    static constexpr Time kHold = std::chrono::milliseconds(2000);

    struct Decision {
        // Report the charger as it was last reported, not as read.
        bool hold = false;
        // Read the chargers again after this time, to end the hold.
        std::optional<Time> recheck_in;
    };

    // |online|: whether any charger is online in this read, at |now|.
    Decision Update(Time now, bool online) {
        if (online) {
            if (!reported_online_) online_since_ = now;
            reported_online_ = true;
            hold_until_.reset();
            return {};
        }
        if (reported_online_) {
            if (!hold_until_ && now - online_since_ < kSettle) hold_until_ = now + kHold;
            if (hold_until_ && now < *hold_until_) return {true, *hold_until_ - now};
        }
        reported_online_ = false;
        hold_until_.reset();
        return {};
    }

    // Whether the charger is held now, as of the last Update().
    bool holding() const { return hold_until_.has_value(); }

  private:
    bool reported_online_ = false;
    Time online_since_{};
    std::optional<Time> hold_until_;
};

}  // namespace pe::health
