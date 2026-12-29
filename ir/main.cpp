//
// SPDX-FileCopyrightText: PixelExperience-Reborn
// SPDX-License-Identifier: Apache-2.0
//
// Consumer IR AIDL service of the Xiaomi ir-spi transmitter (/dev/ir_spi).
// As the stock HAL does, it opens the device for each pattern, sets the
// transfer length with LIRC_SET_SEND_MODE (the length ioctl of the driver)
// and writes the bit stream of ir_spi_encoder.h; the write returns once the
// SPI transfer is done. It registers at start whether or not the device is
// there: ConsumerIrService waits for the declared service at boot.

#include <aidl/android/hardware/ir/BnConsumerIr.h>
#include <android-base/logging.h>
#include <android-base/unique_fd.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <fcntl.h>
#include <linux/lirc.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include <cstdlib>
#include <string>
#include <vector>

#include "ir_spi_encoder.h"

namespace aidl::android::hardware::ir {
namespace {

constexpr char kDevice[] = "/dev/ir_spi";
static_assert(LIRC_SET_SEND_MODE == 0x40046911, "the length ioctl of the stock HAL");

// The carrier frequencies the stock HAL reports (those of the AOSP example HAL).
constexpr int32_t kCarriersHz[] = {30000, 33000, 36000, 38000, 40000, 56000};

void Send(const std::vector<uint32_t>& words) {
    ::android::base::unique_fd fd(TEMP_FAILURE_RETRY(open(kDevice, O_RDWR | O_CLOEXEC)));
    if (!fd.ok()) {
        PLOG(ERROR) << "Cannot open " << kDevice;
        return;
    }
    uint32_t length = static_cast<uint32_t>(words.size() * sizeof(uint32_t));
    if (ioctl(fd.get(), LIRC_SET_SEND_MODE, &length) < 0) {
        PLOG(ERROR) << "Cannot set the transfer length to " << length;
        return;
    }
    const ssize_t written = TEMP_FAILURE_RETRY(write(fd.get(), words.data(), length));
    if (written != static_cast<ssize_t>(length)) {
        PLOG(ERROR) << "Sent " << written << " of " << length << " bytes";
    }
}

}  // namespace

class ConsumerIr : public BnConsumerIr {
  public:
    ::ndk::ScopedAStatus getCarrierFreqs(std::vector<ConsumerIrFreqRange>* ranges) override {
        ranges->clear();
        for (int32_t hz : kCarriersHz) {
            ConsumerIrFreqRange range;
            range.minHz = hz;
            range.maxHz = hz;
            ranges->push_back(range);
        }
        return ::ndk::ScopedAStatus::ok();
    }

    // I/O errors are logged, not returned: ConsumerIrService passes nothing but
    // RemoteException on, so an error status would reach the app as an exception.
    ::ndk::ScopedAStatus transmit(int32_t carrierFreqHz, const std::vector<int32_t>& pattern) override {
        const pe::ir::Transfer transfer = pe::ir::Encode(carrierFreqHz, pattern);
        switch (transfer.status) {
            case pe::ir::Status::kUnsupportedCarrier:
                return ::ndk::ScopedAStatus::fromExceptionCode(EX_UNSUPPORTED_OPERATION);
            case pe::ir::Status::kBadPattern:
                return ::ndk::ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
            case pe::ir::Status::kOk:
                break;
        }
        Send(transfer.words);
        return ::ndk::ScopedAStatus::ok();
    }
};

}  // namespace aidl::android::hardware::ir

int main() {
    using aidl::android::hardware::ir::ConsumerIr;
    // One binder thread: one pattern at a time, as the driver sends them.
    ABinderProcess_setThreadPoolMaxThreadCount(0);
    auto ir = ::ndk::SharedRefBase::make<ConsumerIr>();
    const std::string instance = std::string(ConsumerIr::descriptor) + "/default";
    CHECK_EQ(AServiceManager_addService(ir->asBinder().get(), instance.c_str()), STATUS_OK)
            << "Cannot register " << instance;
    ABinderProcess_joinThreadPool();
    return EXIT_FAILURE;  // joinThreadPool does not return
}
