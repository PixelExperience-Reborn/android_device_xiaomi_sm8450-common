// SPDX-FileCopyrightText: PixelExperience-Reborn
// SPDX-License-Identifier: Apache-2.0
//
// android::Thread::run as the Android 12 libutils (VNDK v31) did it, for the
// stock vendor.xiaomi.hardware.vibratorfeature.service.
//
// The stock vibrator HAL starts, in the constructor of its IVibrator, threads
// whose objects no sp<> owns yet. The Android 12 Thread::run took the first
// strong reference itself (mHoldSelf = this, a plain incStrong); the Android
// 17 one takes it with sp<Thread>::fromExisting(this), and
// RefBase::incStrongRequireStrong aborts on an object that is not owned yet:
// "incStrongRequireStrong() called on ... which isn't already owned". The HAL
// then dies before it registers IVibrator/vibratorfeature, and system_server
// waits for that declared service forever (the boot never leaves the boot
// animation).
//
// tools/blob_fixups.py puts this library first in the DT_NEEDED of the HAL,
// so the dynamic linker binds Thread::run to this definition before the one
// of libutils. For an object not owned yet it takes the first strong
// reference, lets the libutils run() take the reference of the thread, and
// drops its own: the thread owns the object, as on Android 12, and the object
// goes away when the thread ends unless someone else holds it then. Objects
// that are owned already go straight to libutils.

#include <dlfcn.h>

#include <log/log.h>
#include <utils/Thread.h>

namespace android {
namespace {

// RefBase.cpp INITIAL_STRONG_VALUE: the strong count of an object that no
// sp<> has owned yet.
constexpr int32_t kInitialStrongValue = 1 << 28;

using RunFunction = status_t (*)(Thread*, const char*, int32_t, size_t);

RunFunction LibutilsRun() {
    static const RunFunction run =
            reinterpret_cast<RunFunction>(dlsym(RTLD_NEXT, "_ZN7android6Thread3runEPKcim"));
    LOG_ALWAYS_FATAL_IF(run == nullptr, "libutils_thread_shim: no Thread::run after it: %s",
                        dlerror());
    return run;
}

}  // namespace

status_t Thread::run(const char* name, int32_t priority, size_t stack) {
    const RunFunction run = LibutilsRun();
    if (getStrongCount() != kInitialStrongValue) {
        return run(this, name, priority, stack);
    }
    incStrong(this);
    const status_t status = run(this, name, priority, stack);
    decStrong(this);
    return status;
}

}  // namespace android
