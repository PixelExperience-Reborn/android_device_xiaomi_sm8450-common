//
// SPDX-FileCopyrightText: PixelExperience-Reborn
// SPDX-License-Identifier: Apache-2.0
//
// IR patterns as the SPI bit stream of Xiaomi's ir-spi driver
// (drivers/media/rc/ir-spi.c of the mondrian kernel; ir-spi.ko of the stock
// vendor_dlkm). The IR LED hangs on the MOSI line of an SPI bus that the
// driver runs at 1.92 MHz with 32-bit words: each SPI bit keeps the LED on (1)
// or off (0) for 1/1.92 us. The encoding is the one of the stock HAL
// (consumerir.qcom.so of OS3.0.8.0), bit for bit:
//  - the edges of the pattern are its running sums less 5 us;
//  - bit b, at b * 1000 / 1920 us (rounded down), belongs to the first entry
//    whose edge it does not pass; even entries are marks, odd ones spaces;
//  - in a mark the carrier: periods of (1920000 + f / 2) / f bits whose first
//    2/5 (rounded down) are on, restarting with every mark;
//  - the bits fill 32-bit words from bit 31 down (the SPI controller shifts
//    each word out from its top bit);
//  - the transfer, in bytes, is rounded up to a multiple of 1024, the rest
//    off, so the LED is off at the end whatever the number of entries;
//  - patterns are at most 1118481 us long after the 5 us (the stock limit).
// Carriers of fewer than 3 SPI bits a period (above 768 kHz) are refused:
// their periods have no off part.

#pragma once

#include <cstddef>
#include <cstdint>
#include <vector>

namespace pe::ir {

constexpr int64_t kSpiHz = 1920000;
constexpr int64_t kEdgeLeadUs = 5;
constexpr int64_t kMaxPatternUs = 1118481;
constexpr size_t kLengthAlign = 1024;
constexpr int64_t kMinPeriodBits = 3;

enum class Status { kOk, kUnsupportedCarrier, kBadPattern };

struct Transfer {
    Status status = Status::kBadPattern;
    // The bit stream; size() * 4 bytes is the transfer length.
    std::vector<uint32_t> words;
};

inline int64_t CarrierPeriodBits(int32_t carrier_hz) {
    return (kSpiHz + carrier_hz / 2) / carrier_hz;
}

inline Transfer Encode(int32_t carrier_hz, const std::vector<int32_t>& pattern) {
    Transfer out;
    if (carrier_hz <= 0 || CarrierPeriodBits(carrier_hz) < kMinPeriodBits) {
        out.status = Status::kUnsupportedCarrier;
        return out;
    }
    std::vector<int64_t> edges;
    edges.reserve(pattern.size());
    int64_t sum = -kEdgeLeadUs;
    for (int32_t entry : pattern) {
        if (entry <= 0) return out;
        sum += entry;
        if (sum > kMaxPatternUs) return out;
        edges.push_back(sum);
    }
    if (edges.empty() || edges.back() <= 0) return out;

    const int64_t period = CarrierPeriodBits(carrier_hz);
    const int64_t on_bits = period * 2 / 5;
    const int64_t bits = edges.back() * kSpiHz / 1000000;
    const size_t bytes = static_cast<size_t>((bits + 7) / 8);
    const size_t length = (bytes + kLengthAlign - 1) / kLengthAlign * kLengthAlign;
    out.words.assign(length / sizeof(uint32_t), 0);

    size_t entry = 0;
    int64_t phase = 0;
    for (int64_t b = 0; b < bits; ++b) {
        const int64_t t = b * 1000000 / kSpiHz;
        while (entry < edges.size() && t > edges[entry]) ++entry;
        bool on = false;
        if (entry < edges.size() && entry % 2 == 0) {
            on = phase < on_bits;
            ++phase;
            if (!on && phase == period) phase = 0;
        } else {
            phase = 0;
        }
        if (on) out.words[static_cast<size_t>(b / 32)] |= 1u << (31 - b % 32);
    }
    out.status = Status::kOk;
    return out;
}

}  // namespace pe::ir
