// SPDX-FileCopyrightText: PixelExperience-Reborn
// SPDX-License-Identifier: Apache-2.0
//
// Stock vendor blobs construct android::GraphicBuffer themselves: operator
// new with the Android 12 size of the object (0x100 bytes), then the libui
// constructor. Since Android 16 GraphicBuffer ends with a DependencyMonitor
// (a name, a mutex and a ring buffer of fence dependencies), and the
// Android 17 constructor writes far past 0x100 bytes into the heap.
// tools/blob_fixups.py makes these allocations 0x1000 bytes (mov w0, #0x1000)
// and adds this library to the DT_NEEDED of the patched blobs, so that it is
// built with them: the build fails here if the Android 17 object outgrows
// that size. The members the blobs read stay where they were (the new one
// is the last).
//
// The library exports nothing.

#include <cstddef>
#include <new>

#include <ui/GraphicBuffer.h>

static_assert(sizeof(android::GraphicBuffer) <= 0x1000,
              "the size blob_fixups.py patches into the GraphicBuffer allocations is too small");
static_assert(alignof(android::GraphicBuffer) <= __STDCPP_DEFAULT_NEW_ALIGNMENT__,
              "operator new(size_t) does not align android::GraphicBuffer");
