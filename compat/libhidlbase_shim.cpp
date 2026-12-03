// SPDX-FileCopyrightText: PixelExperience-Reborn
// SPDX-License-Identifier: Apache-2.0
//
// libhidlbase (hwbinder) symbols of Android 12 that stock vendor blobs import
// and that the Android 17 libhidlbase no longer exports. The blobs get this
// library as an extra DT_NEEDED (tools/blob_fixups.py).

#include <string.h>

#include <hwbinder/Parcel.h>

namespace android {
namespace hardware {

// Parcel::setData(const uint8_t*, size_t), removed from libhwbinder after
// Android 12 (the stock VNDK v31 libhidlbase still has it). Imported by
// vendor.libdpmframework.so, which vendor.dpmd needs: the vendor linker binds
// every symbol at load (BIND_NOW), so without it the daemon does not start.
extern "C" status_t _ZN7android8hardware6Parcel7setDataEPKhm(Parcel* parcel, const uint8_t* buffer,
                                                             size_t len) {
    parcel->freeData();
    status_t err = parcel->setDataSize(len);
    if (err == NO_ERROR && len > 0) {
        memcpy(const_cast<uint8_t*>(parcel->data()), buffer, len);
    }
    return err;
}

}  // namespace hardware
}  // namespace android
