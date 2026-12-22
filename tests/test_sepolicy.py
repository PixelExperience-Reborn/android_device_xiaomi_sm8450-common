"""Vendor SELinux policy: Qualcomm sm8450 policy plus the Xiaomi part (sepolicy/vendor).

BoardConfigCommon.mk includes device/qcom/sepolicy_vndr/sm8450/SEPolicy.mk (the
Qualcomm part of the stock OS3.0.8.0 policy, with the system_ext and product
policy of device/qcom/sepolicy). tools/gen_bringup_sepolicy.py writes, from the
stock policy, what Xiaomi adds on top of it. Every service the shipped init
scripts start needs a domain transition (init refuses it otherwise, even
permissive); every context entry needs a declared type, and a key both parts
label fails checkfc. Permissive is for userdebug/eng only.

The Qualcomm trees are looked up in PE_QCOM_SEPOLICY_VNDR / PE_QCOM_SEPOLICY,
the source tree (device/qcom/...), sibling clones or .ci/ (scaffold-check);
the tests that need them skip with a reason when they are missing.
"""
import importlib.util
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sibling(*names):
    for base in (ROOT.parent, ROOT / ".ci"):
        for name in names:
            if (base / name).is_dir():
                return base / name
    return None


def qcom_roots():
    vndr, qssi = os.environ.get("PE_QCOM_SEPOLICY_VNDR"), os.environ.get("PE_QCOM_SEPOLICY")
    candidates = [(Path(vndr), Path(qssi))] if vndr and qssi else []
    device = ROOT.parents[1].parent  # device/ of a source tree (device/xiaomi/sm8450-common)
    candidates += [(device / "qcom/sepolicy_vndr/sm8450", device / "qcom/sepolicy"),
                   (ROOT.parent / "device_qcom_sepolicy_vndr_sm8450", ROOT.parent / "device_qcom_sepolicy"),
                   (ROOT / ".ci/sepolicy_vndr", ROOT / ".ci/sepolicy")]
    for v, q in candidates:
        if (v / "SEPolicy.mk").is_file() and (q / "generic").is_dir():
            return v, q
    return None


def load_generator():
    spec = importlib.util.spec_from_file_location("gen_bringup_sepolicy", ROOT / "tools/gen_bringup_sepolicy.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


DEVICE = sibling("mondrian", "android_device_xiaomi_mondrian")
TREES = [ROOT] + ([DEVICE] if DEVICE else [])
GEN = load_generator()
QCOM_ROOTS = qcom_roots()
QCOM = GEN.Qcom(*QCOM_ROOTS) if QCOM_ROOTS else None
# Types of the AOSP 17 platform policy the contexts use (same_process_hal_file:
# the stock label of the vendor libraries apps and platform processes load;
# hal_*_service: the AIDL HAL services, such as hal_vibrator_service of the
# HyperOS vibrator HAL of mondrian).
AOSP = re.compile(r"^(hal_\w+_default_exec|hal_\w+_hwservice|hal_\w+_service|rild_exec|tee_exec|mediacodec_exec|nfc_device|gpu_device"
                  r"|same_process_hal_file)$")
CONTEXTS = ("file_contexts", "hwservice_contexts", "service_contexts")


def declared(dirs=("vendor", "source")):
    types = set()
    for tree in TREES:
        for d in dirs:
            for te in sorted((tree / "sepolicy" / d).glob("*.te")):
                types |= set(re.findall(r"(?m)^\s*type\s+([\w-]+)", te.read_text()))
    return types


def entries(tree, name):
    for d in ("vendor", "source"):
        f = tree / "sepolicy" / d / name
        for line in f.read_text().splitlines() if f.is_file() else ():
            line = line.split("#")[0].strip()
            if line:
                yield f, line.split()[0], line.split()[-1]


def qcom_policy_text():
    vendor, _ = QCOM_ROOTS
    return "\n".join(f.read_text() for d in GEN.QCOM_VENDOR_DIRS for f in sorted((vendor / d).glob("*.te")))


def associates(text, ctype):
    return any(re.search(rf"\b{ctype}\b", m) for m in
               re.findall(r"(?m)^\s*allow\s*(\{[^}]*\}|\S+)\s*self:filesystem\s+associate;", text))


class SepolicyTest(unittest.TestCase):
    def need_qcom(self):
        if QCOM is None:
            self.skipTest("Qualcomm policy not found: set PE_QCOM_SEPOLICY_VNDR (device/qcom/sepolicy_vndr/sm8450) "
                          "and PE_QCOM_SEPOLICY (device/qcom/sepolicy)")

    def test_context_types_are_declared(self):
        self.need_qcom()
        types = declared() | QCOM.types
        for tree in TREES:
            for name in CONTEXTS:
                for f, key, ctx in entries(tree, name):
                    ctype = ctx.split(":")[2]
                    with self.subTest(tree=tree.name, file=f.parent.name, key=key):
                        self.assertTrue(ctype in types or AOSP.match(ctype), ctype)

    def test_xiaomi_part_does_not_redeclare_qualcomm(self):
        # A type declared twice fails the compile; a key labelled twice fails checkfc when the
        # contexts differ and is dead weight when they agree. Debug types: userdebug and eng builds.
        self.need_qcom()
        self.assertFalse(declared() & (QCOM.types | QCOM.debug_types))
        for tree in TREES:
            for name in CONTEXTS:
                for f, key, ctx in entries(tree, name):
                    with self.subTest(tree=tree.name, file=f"{f.parent.name}/{name}", key=key):
                        self.assertNotIn(key, QCOM.keys[name])

    def test_qualcomm_policy_covers_the_platform_daemons(self):
        # Domains and labels of the Qualcomm services and scripts the trees start (stock: same policy).
        self.need_qcom()
        te, fc, hw = qcom_policy_text(), QCOM.keys["file_contexts"], QCOM.keys["hwservice_contexts"]
        for domain in ("vendor_qti_init_shell", "vendor_pd_mapper", "vendor_per_mgr", "vendor_qrtr",
                       "vendor_wcnss_service", "vendor_hal_keymint_qti", "vendor_hal_gatekeeper_qti",
                       "vendor_sensors", "vendor_adsprpcd", "vendor_cdsprpcd", "qti_display_boot",
                       "vendor_dpmd_vndr", "vendor_hal_dpmQmiMgr"):
            self.assertIn(f"init_daemon_domain({domain})", te)
        labels = {"/(vendor|system/vendor)/bin/init\\.qti\\.qcv\\.sh": "vendor_qti_init_shell_exec",
                  "/(vendor|system/vendor)/bin/init\\.class_main\\.sh": "vendor_qti_init_shell_exec",
                  "/(vendor|system/vendor)/bin/init\\.qti\\.kernel\\.sh": "vendor_qti_init_shell_exec",
                  "/vendor/bin/hw/qcrilNrd": "rild_exec", "/vendor/bin/qseecomd": "tee_exec",
                  "/vendor/bin/vendor.dpmd": "vendor_dpmd_vndr_exec",
                  "/(vendor|system/vendor)/bin/dpmQmiMgr": "vendor_hal_dpmQmiMgr_exec"}
        for path, ctype in labels.items():
            self.assertEqual(fc.get(path), f"u:object_r:{ctype}:s0", path)
        self.assertEqual(hw.get("com.qualcomm.qti.dpm.api::IdpmQmi"), "u:object_r:vendor_hal_dpmqmi_hwservice:s0")
        self.assertEqual(hw.get("vendor.qti.hardware.dpmservice::IDpmService"),
                         "u:object_r:vendor_hal_dpmapi_hwservice:s0")

    def test_generated_policy_has_no_allow_rules(self):
        te = (ROOT / "sepolicy/vendor/bringup.te").read_text()
        # Services started through /vendor/bin/sh (stock transition).
        self.assertIn("domain_auto_trans(init, vendor_shell_exec, vendor_qti_init_shell)", te)
        for tree in TREES:
            text = (tree / "sepolicy/vendor/bringup.te").read_text()
            for rule in (l for l in text.splitlines() if l.startswith("allow ")):
                self.assertRegex(rule, r"^allow (\w+) self:filesystem associate;$")

    def test_device_nodes_are_not_labelled_again(self):
        # The Qualcomm policy labels them (/dev/kgsl-3d0 gpu_device, /dev/nq-nci nfc_device).
        for tree in TREES:
            for name in ("vendor", "source"):
                fc = tree / "sepolicy" / name / "file_contexts"
                if fc.exists():
                    self.assertNotRegex(fc.read_text(), r"(?m)^/dev/(kgsl-3d0|nq-nci)\s")

    def test_mount_contexts_are_declared(self):
        # context= with an undeclared type, or one that may not associate with its
        # filesystem, fails the mount with EINVAL, even permissive.
        self.need_qcom()
        aosp = {"oemfs", "app_fusefs"}
        trees_te = "\n".join(te.read_text() for tree in TREES for d in ("vendor", "source")
                             for te in sorted((tree / "sepolicy" / d).glob("*.te")))
        policy = qcom_policy_text() + "\n" + trees_te
        types = declared() | QCOM.types | aosp
        seen = set()
        for tree in TREES:
            for f in sorted((tree / "rootdir").rglob("*")):
                if not f.is_file() or not (f.suffix == ".rc" or "fstab" in f.name):
                    continue
                for line in f.read_text(errors="replace").splitlines():
                    if line.lstrip().startswith("#"):
                        continue
                    for ctype in re.findall(r"context=u:object_r:(\w+):s0", line):
                        seen.add(ctype)
                        with self.subTest(file=f.name, type=ctype):
                            self.assertIn(ctype, types)
                            if ctype not in aosp:
                                self.assertTrue(associates(policy, ctype), ctype)
        self.assertTrue({"firmware_file", "bt_firmware_file", "vendor_qmcs_file"} <= seen)

    def test_vibrator_hal_may_upload_haptic_effects(self):
        te = (ROOT / "sepolicy/vendor/hal_vibrator_default.te").read_text()
        self.assertIn("allow hal_vibrator_default input_device:chr_file ioctl;", te)
        self.assertIn("allowxperm hal_vibrator_default input_device:chr_file ioctl { 0x4580 0x4581 };", te)

    def test_qti_daemon_may_watch_its_state_and_open_qrtr(self):
        te = (ROOT / "sepolicy/vendor/vendor_qti.te").read_text()
        self.assertIn("allow vendor_qti vendor_data_file:dir { read watch };", te)
        self.assertIn("allow vendor_qti self:qipcrtr_socket create_socket_perms_no_ioctl;", te)

    def test_board_includes_qualcomm_policy_then_xiaomi_part(self):
        board = "\n".join(l for l in (ROOT / "BoardConfigCommon.mk").read_text().splitlines()
                          if not l.lstrip().startswith("#"))
        include = "include device/qcom/sepolicy_vndr/sm8450/SEPolicy.mk"
        vendor = "BOARD_VENDOR_SEPOLICY_DIRS += $(COMMON_PATH)/sepolicy/vendor"
        self.assertIn(include, board)
        self.assertIn(vendor, board)
        self.assertLess(board.index(include), board.index(vendor))
        # The QSSI makefile runs append.sh while the makefiles are read: never included.
        self.assertNotIn("device/qcom/sepolicy/SEPolicy.mk", board)
        self.assertIn("TARGET_BOARD_PLATFORM := taro", board)

    def test_qualcomm_makefile_suits_android_17(self):
        self.need_qcom()
        vendor, _ = QCOM_ROOTS
        mk = "\n".join(l for l in (vendor / "SEPolicy.mk").read_text().splitlines() if not l.lstrip().startswith("#"))
        # KATI_obsolete_var in Android 17 build/make/core/config.mk: any use is an error.
        for var in ("BOARD_SYSTEM_EXT_PREBUILT_DIR", "BOARD_PRODUCT_PREBUILT_DIR"):
            self.assertNotRegex(mk, rf"\b{var}\b")
        self.assertIn("$(SEPOLICY_PATH)/generic/vendor/$(TARGET_BOARD_PLATFORM)", mk)
        for d in GEN.QCOM_VENDOR_DIRS:
            self.assertTrue((vendor / d).is_dir(), d)

    def test_permissive_only_off_user_builds(self):
        board = "\n".join(l for l in (ROOT / "BoardConfigCommon.mk").read_text().splitlines()
                          if not l.lstrip().startswith("#"))
        self.assertRegex(board, r"ifneq \(\$\(TARGET_BUILD_VARIANT\),user\)\n"
                                r"BOARD_BOOTCONFIG \+= androidboot\.selinux=permissive\nendif")
        self.assertNotIn("selinux=permissive", re.sub(r"ifneq \(\$\(TARGET_BUILD_VARIANT\),user\)\n"
                                                      r"BOARD_BOOTCONFIG \+= androidboot\.selinux=permissive\nendif",
                                                      "", board))
        if DEVICE:
            self.assertIn("BOARD_VENDOR_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy/vendor",
                          (DEVICE / "BoardConfig.mk").read_text())

    def test_generated_files_are_current(self):
        stock, aosp = os.environ.get("PE_STOCK_ROOT"), os.environ.get("PE_AOSP_SEPOLICY")
        if not (stock and aosp):
            self.skipTest("set PE_STOCK_ROOT (extracted OTA) and PE_AOSP_SEPOLICY (system/sepolicy)")
        self.need_qcom()
        vendor, system = QCOM_ROOTS
        subprocess.run([sys.executable, "-I", str(ROOT / "tools/gen_bringup_sepolicy.py"), "--stock", stock,
                        "--aosp", aosp, "--qcom-vendor", str(vendor), "--qcom-system", str(system), "--check"],
                       check=True)


if __name__ == "__main__":
    unittest.main()
