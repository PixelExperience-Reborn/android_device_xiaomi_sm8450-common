// SPDX-FileCopyrightText: PixelExperience-Reborn
// SPDX-License-Identifier: Apache-2.0
//
// libgui of Android 15 as the JNI libraries of the HyperOS camera app use it
// (system_ext/lib64/libcamera_algoup_jni.xiaomi.so and
// libcamera_mianode_jni.xiaomi.so). They get this library as an extra
// DT_NEEDED (tools/blob_fixups.py).
//
// Both libraries turn a java Surface into an ANativeWindow and connect it
// for CPU rendering with a virtual call through slot 43 of the vtable of
// android::Surface, Surface::connect(int, const sp<IProducerListener>&,
// bool) on Android 15. The Android 17 Surface has other virtual functions
// in other slots, so blob_fixups.py points the call at slot 23,
// Surface::connect(int): it connects the same way with a stub listener,
// which is what the empty listener of the blobs did. The constructor below
// checks that slot 23 is that function in the libgui of the build and
// stops the process otherwise, instead of letting the camera call an
// unrelated function.

#include <cstddef>

#include <log/log.h>

// Before Android 17, BnProducerListener had its own onBufferDetached(int);
// the listener class of the blobs keeps it in its vtable. libgui never calls
// it here: the patched call does not pass that listener to libgui.
extern "C" void BnProducerListenerOnBufferDetached(void* /* this */, int /* slot */)
        __asm__("_ZN7android18BnProducerListener16onBufferDetachedEi");

extern "C" void BnProducerListenerOnBufferDetached(void*, int) {}

// android::Surface::connect(int api) and the vtable of android::Surface,
// both exported by libgui. The vtable symbol points at the offset to the
// top and the type info; the virtual functions follow.
extern "C" void SurfaceConnectApi() __asm__("_ZN7android7Surface7connectEi");
extern "C" const void* const kSurfaceVtable[] __asm__("_ZTVN7android7SurfaceE");

namespace {

constexpr size_t kVtableHeader = 2;
// The slot blob_fixups.py writes into the patched loads (imm12 = 23).
constexpr size_t kConnectSlot = 23;

__attribute__((constructor)) void CheckSurfaceConnectSlot() {
    const void* slot = kSurfaceVtable[kVtableHeader + kConnectSlot];
    LOG_ALWAYS_FATAL_IF(slot != reinterpret_cast<const void*>(&SurfaceConnectApi),
                        "libgui_shim: slot %zu of the vtable of android::Surface is not "
                        "Surface::connect(int); update the camera JNI fixups",
                        kConnectSlot);
}

}  // namespace
