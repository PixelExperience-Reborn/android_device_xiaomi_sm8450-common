# SPDX-License-Identifier: Apache-2.0
"""What the stock blobs need from the tree on Android 17.

- tools/blob_fixups.py FIXUPS name files of the proprietary lists, and the
  libraries add_needed gives them exist: AOSP libraries or the shims of
  compat/ (Android.bp), in the partition of the blob.
- The stock .rc files declare HIDL interfaces that exist only as
  prebuilts; Android.bp declares them (prebuilt_hidl_interfaces) for the
  host init verifier.
"""
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from blob_fixups import FIXUPS  # noqa: E402

MONDRIAN = next((p for p in (ROOT.parent / "android_device_xiaomi_mondrian", ROOT.parent / "mondrian",
                             ROOT / ".ci/android_device_xiaomi_mondrian") if p.is_dir()), None)
STOCK = next((p for p in (Path(os.environ.get("MONDRIAN_STOCK_FS", "/nonexistent")), Path("/home/user/fw/fs"))
              if (p / "vendor/etc/init").is_dir()), None)
# AOSP libraries the fixups add (built for the vendor by Android 17).
AOSP = {"android.hardware.security.rkp-V1-ndk.so"}


def listed(path):
    """The installed paths of a proprietary list (the <dst> of <src>:<dst> lines)."""
    return {line.split("|")[0].split(";")[0].lstrip("-").split(":")[-1]
            for line in path.read_text().splitlines() if line.strip() and not line.startswith("#")}


def blueprint_names(*trees):
    names = {}
    for tree in trees:
        text = (tree / "Android.bp").read_text()
        for kind, body in re.findall(r"(?m)^(\w+) \{(.*?)^\}", text, re.S):
            name = re.search(r'name: "([^"]+)"', body)
            if name:
                names[name[1]] = (kind, body)
    return names


class FixupsTest(unittest.TestCase):
    def test_every_fixup_names_a_listed_file(self):
        files = listed(ROOT / "proprietary-files.txt")
        if MONDRIAN:
            files |= listed(MONDRIAN / "proprietary-files.txt")
        for entry in FIXUPS:
            if MONDRIAN or entry in files:  # without mondrian, its entries cannot be checked
                self.assertIn(entry, files)

    def test_added_libraries_exist(self):
        modules = blueprint_names(ROOT)
        for entry, fixups in FIXUPS.items():
            for name, *args in fixups:
                if name not in ("add_needed", "replace_needed"):
                    continue
                for lib in args[0] if name == "add_needed" else [args[1]]:
                    module = lib.removesuffix(".so")
                    with self.subTest(entry=entry, lib=lib):
                        if lib in AOSP:
                            continue
                        kind, body = modules[module]
                        self.assertEqual(kind, "cc_library_shared")
                        # Installed in the partition of the blob that needs it.
                        if entry.startswith("system_ext/"):
                            self.assertIn("system_ext_specific: true", body)
                        else:
                            self.assertIn("vendor: true", body)
                        for src in re.findall(r'"(compat/[^"]+)"', body):
                            self.assertTrue((ROOT / src).exists(), src)

    def test_vibrator_hal_runs_threads_as_android_12(self):
        """The stock vibrator HAL starts threads of objects no sp<> owns yet.

        Android 17 Thread::run takes its reference with sp::fromExisting and
        aborts on them; libutils_thread_shim, first in the DT_NEEDED of the HAL,
        takes the first reference as Android 12 did.
        """
        entry = "vendor/bin/hw/vendor.xiaomi.hardware.vibratorfeature.service"
        self.assertIn(("add_needed", ["libutils_thread_shim.so"], True), FIXUPS[entry])
        shim = (ROOT / "compat/libutils_thread_shim.cpp").read_text()
        # The same function, by its signature and by its mangled name.
        self.assertIn("status_t Thread::run(const char* name, int32_t priority, size_t stack)", shim)
        self.assertIn('dlsym(RTLD_NEXT, "_ZN7android6Thread3runEPKcim")', shim)
        self.assertIn("constexpr int32_t kInitialStrongValue = 1 << 28;", shim)

    def test_mfp_daemon_gets_the_android_12_ahandler(self):
        """The stock daemon's handlers keep their own fields from offset 88.

        The Android 12 AHandler ends there (32-bit message counter, no lock);
        the Android 17 one adds a 64-bit counter and a Mutex at offset 96.
        """
        self.assertIn(("replace_needed", "libstagefright_foundation.so", "libsfoundation_v31.so"),
                      FIXUPS["vendor/bin/hw/mfp-daemon"])
        header = (ROOT / "compat/stagefright_foundation-v31/include/media/stagefright/foundation"
                  / "AHandler.h").read_text()
        fields = header[header.index("private:"):]
        self.assertIn("uint32_t mMessageCounter;", fields)
        self.assertNotIn("Mutex", fields)
        self.assertTrue((ROOT / "compat/stagefright_foundation-v31/NOTICE").is_file())

    def test_camera_jni_calls_the_slot_libgui_shim_checks(self):
        """The patched load is ldr x8, [x8, #8 * slot] with the slot libgui_shim checks."""
        slot = int(re.search(r"kConnectSlot = (\d+);", (ROOT / "compat/libgui_shim.cpp").read_text())[1])
        for lib in ("libcamera_algoup_jni.xiaomi.so", "libcamera_mianode_jni.xiaomi.so"):
            with self.subTest(lib=lib):
                ops = {name: args for name, *args in FIXUPS[f"system_ext/lib64/{lib}"]}
                self.assertEqual(ops["add_needed"], [["libgui_shim.so"]])
                loads = [(old, new) for _, old, new in ops["binary_patch"][0]
                         if int.from_bytes(bytes.fromhex(old), "little") & 0xFFC003FF == 0xF9400108]
                ((old, new),) = loads
                for value, expected in ((old, 43), (new, slot)):
                    insn = int.from_bytes(bytes.fromhex(value), "little")
                    self.assertEqual(insn & 0xFFC003FF, 0xF9400108)  # ldr x8, [x8, #imm]
                    self.assertEqual((insn >> 10) & 0xFFF, expected)

    def test_graphicbuffer_allocations_have_the_size_libui_shim_checks(self):
        size = int(re.search(r"sizeof\(android::GraphicBuffer\) <= (0x[0-9a-f]+)",
                             (ROOT / "compat/libui_shim.cpp").read_text())[1], 16)
        patched = [entry for entry, fixups in FIXUPS.items() if ("add_needed", ["libui_shim.so"]) in fixups]
        self.assertEqual(len(patched), 3)
        for entry in patched:
            ops = {name: args for name, *args in FIXUPS[entry]}
            for _, old, new in ops["binary_patch"][0]:
                with self.subTest(entry=entry, new=new):
                    for value, expected in ((old, 0x100), (new, size)):
                        insn = int.from_bytes(bytes.fromhex(value), "little")
                        self.assertEqual(insn & 0xFFE0001F, 0x52800000)  # movz w0, #imm
                        self.assertEqual((insn >> 5) & 0xFFFF, expected)

    @unittest.skipUnless(MONDRIAN, "needs the mondrian tree")
    def test_mondrian_vendor_namespace_sees_the_shims(self):
        self.assertIn("'device/xiaomi/sm8450-common',", (MONDRIAN / "extract-files.py").read_text())


@unittest.skipUnless(STOCK and MONDRIAN, "needs the stock vendor (MONDRIAN_STOCK_FS) and the mondrian tree")
class PrebuiltHidlInterfacesTest(unittest.TestCase):
    def test_vendor_interfaces_of_the_stock_rc_files_are_declared(self):
        declared = set()
        for _name, (kind, body) in blueprint_names(ROOT, MONDRIAN).items():
            if kind == "prebuilt_hidl_interfaces":
                declared |= set(re.findall(r'"([\w.]+@\d+\.\d+::\w+)"', body))
        files = listed(ROOT / "proprietary-files.txt") | listed(MONDRIAN / "proprietary-files.txt")
        for path in sorted(f for f in files if f.endswith(".rc")):
            for line in (STOCK / path).read_text(errors="ignore").splitlines():
                m = re.match(r"\s*interface\s+([\w.]+@\d+\.\d+::\w+)", line)
                if m and m[1].startswith(("vendor.", "com.")):
                    self.assertIn(m[1], declared, path)


if __name__ == "__main__":
    unittest.main()
