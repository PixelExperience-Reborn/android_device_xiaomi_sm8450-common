#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Fixups applied to the stock blobs after their OTA hash is checked.

The stock vendor was built for Android 12. Its AIDL clients link the NDK
backends under their Android 12 names, `<interface>-V<n>-ndk_platform.so`;
Android 17 builds the same libraries as `<interface>-V<n>-ndk.so`. The
DT_NEEDED entries are renamed in place in .dynstr (the new name is
shorter), so nothing else in the ELF moves. Only AOSP interfaces
(android.*) are renamed: the vendor's own interfaces (vendor.qti.*) ship
under their -ndk_platform names in the same proprietary lists.

FIXUPS lists what else single blobs need on Android 17 (add_needed,
unversion_imports, replace_needed, binary_patch, regex_replace); apply() runs
them on a copied file.
"""
import re
import struct
from pathlib import Path

DT_NEEDED = 1
NDK_PLATFORM = re.compile(r"^(android\..+-V\d+)-ndk_platform\.so$")


class ElfError(ValueError):
    pass


def _layout(data):
    if data[:4] != b"\x7fELF":
        return None
    if data[5] != 1:
        raise ElfError("big-endian ELF")
    if data[4] == 2:
        return {"shoff": struct.unpack_from("<Q", data, 0x28)[0],
                "shentsize": struct.unpack_from("<H", data, 0x3A)[0],
                "shnum": struct.unpack_from("<H", data, 0x3C)[0],
                "shstrndx": struct.unpack_from("<H", data, 0x3E)[0],
                "sh": "<IIQQQQIIQQ", "dyn": "<qQ"}
    if data[4] == 1:
        return {"shoff": struct.unpack_from("<I", data, 0x20)[0],
                "shentsize": struct.unpack_from("<H", data, 0x2E)[0],
                "shnum": struct.unpack_from("<H", data, 0x30)[0],
                "shstrndx": struct.unpack_from("<H", data, 0x32)[0],
                "sh": "<IIIIIIIIII", "dyn": "<iI"}
    raise ElfError("unknown ELF class")


def _sections(data, layout):
    out = []
    for i in range(layout["shnum"]):
        name, typ, _flags, _addr, offset, size, link, _info, _align, entsize = struct.unpack_from(
            layout["sh"], data, layout["shoff"] + i * layout["shentsize"])
        out.append({"name": name, "type": typ, "offset": offset, "size": size, "link": link,
                    "entsize": entsize})
    return out


def needed(data):
    """[(offset in file, name)] of the DT_NEEDED strings of an ELF image."""
    layout = _layout(data)
    if layout is None:
        return []
    sections = _sections(data, layout)
    result = []
    for section in sections:
        if section["type"] != 6:  # SHT_DYNAMIC
            continue
        strtab = sections[section["link"]]
        size = struct.calcsize(layout["dyn"])
        for i in range(section["size"] // size):
            tag, value = struct.unpack_from(layout["dyn"], data, section["offset"] + i * size)
            if tag == 0:
                break
            if tag == DT_NEEDED:
                start = strtab["offset"] + value
                end = data.index(b"\0", start)
                result.append((start, data[start:end].decode()))
    return result


def rename_ndk_platform(path):
    """Rename the -ndk_platform DT_NEEDED entries of an ELF file in place.

    Returns the list of (old, new) names changed; non-ELF files are left alone.
    """
    path = Path(path)
    data = bytearray(path.read_bytes())
    changes = []
    for offset, name in needed(bytes(data)):
        match = NDK_PLATFORM.match(name)
        if not match:
            continue
        new = match.group(1) + "-ndk.so"
        old_len = len(name.encode())
        data[offset:offset + old_len] = new.encode() + b"\0" * (old_len - len(new.encode()))
        changes.append((name, new))
    if changes:
        path.write_bytes(bytes(data))
    return changes


# --- ELF rewriting -----------------------------------------------------------

PT_LOAD, PT_DYNAMIC, PT_NOTE = 1, 2, 4
PF_W, PF_R = 2, 4
SHT_STRTAB, SHT_DYNAMIC, SHT_DYNSYM = 3, 6, 11
SHT_GNU_VERNEED, SHT_GNU_VERSYM = 0x6FFFFFFE, 0x6FFFFFFF
DT_NULL, DT_STRTAB, DT_STRSZ = 0, 5, 10
SHN_UNDEF = 0
VER_NDX_GLOBAL = 1


class FixupError(ValueError):
    pass


def _align(value, alignment):
    return (value + alignment - 1) // alignment * alignment


class _Elf:
    """Program headers, section headers and dynamic table of a little-endian ELF."""

    def __init__(self, data):
        if data[:4] != b"\x7fELF":
            raise ElfError("not an ELF file")
        if data[5] != 1:
            raise ElfError("big-endian ELF")
        self.data = data
        if data[4] == 2:
            self.phoff, self.shoff = struct.unpack_from("<QQ", data, 0x20)
            self.phentsize, self.phnum, self.shentsize, self.shnum = struct.unpack_from("<HHHH", data, 0x36)
            self.ph = ("<IIQQQQQQ", ("type", "flags", "offset", "vaddr", "paddr", "filesz", "memsz", "align"))
            self.sh_fmt, self.dyn_fmt = "<IIQQQQIIQQ", "<qQ"
            self.sym = ("<IBBHQQ", 0, 3)  # format, index of st_name, index of st_shndx
        elif data[4] == 1:
            self.phoff, self.shoff = struct.unpack_from("<II", data, 0x1C)
            self.phentsize, self.phnum, self.shentsize, self.shnum = struct.unpack_from("<HHHH", data, 0x2A)
            self.ph = ("<IIIIIIII", ("type", "offset", "vaddr", "paddr", "filesz", "memsz", "flags", "align"))
            self.sh_fmt, self.dyn_fmt = "<IIIIIIIIII", "<iI"
            self.sym = ("<IIIBBH", 0, 5)
        else:
            raise ElfError("unknown ELF class")

    def phdrs(self):
        fmt, names = self.ph
        return [dict(zip(names, struct.unpack_from(fmt, self.data, self.phoff + i * self.phentsize)))
                for i in range(self.phnum)]

    def write_phdrs(self, phdrs):
        fmt, names = self.ph
        for i, ph in enumerate(phdrs):
            struct.pack_into(fmt, self.data, self.phoff + i * self.phentsize, *(ph[n] for n in names))

    _SH = ("name", "type", "flags", "addr", "offset", "size", "link", "info", "addralign", "entsize")

    def sections(self):
        return [dict(zip(self._SH, struct.unpack_from(self.sh_fmt, self.data, self.shoff + i * self.shentsize)))
                for i in range(self.shnum)]

    def write_section(self, index, section):
        struct.pack_into(self.sh_fmt, self.data, self.shoff + index * self.shentsize,
                         *(section[n] for n in self._SH))

    def offset_of(self, vaddr):
        for ph in self.phdrs():
            if ph["type"] == PT_LOAD and ph["vaddr"] <= vaddr < ph["vaddr"] + ph["filesz"]:
                return ph["offset"] + vaddr - ph["vaddr"]
        raise ElfError(f"address {vaddr:#x} is not in a loaded segment")

    def dynamic(self):
        """[(tag, value)] of PT_DYNAMIC up to and including DT_NULL."""
        ph = next((p for p in self.phdrs() if p["type"] == PT_DYNAMIC), None)
        if ph is None:
            raise ElfError("no PT_DYNAMIC")
        size = struct.calcsize(self.dyn_fmt)
        entries = []
        for i in range(ph["filesz"] // size):
            tag, value = struct.unpack_from(self.dyn_fmt, self.data, ph["offset"] + i * size)
            entries.append((tag, value))
            if tag == DT_NULL:
                return entries
        raise ElfError("PT_DYNAMIC has no DT_NULL")

    def cstring(self, offset):
        return bytes(self.data[offset:self.data.index(b"\0", offset)]).decode()


def add_needed(path, libraries, first=False):
    """Add DT_NEEDED entries to an ELF file, after its own ones.

    With first=True they go before its own ones instead: the dynamic linker
    binds an import to the first library of the breadth-first DT_NEEDED
    order that defines it, so a shim placed first interposes a symbol of a
    library the file needs, and reaches the original with dlsym(RTLD_NEXT).

    The stock blobs have no spare dynamic entry, so, as patchelf does, the
    file gets a new read-write PT_LOAD segment at its end holding the
    string table (the old one plus the new names, so every old offset
    stays valid) and the dynamic table (the old one plus the new entries).
    PT_DYNAMIC, DT_STRTAB, DT_STRSZ and the .dynamic and .dynstr section
    headers point to them: bionic's ElfReader checks that .dynamic matches
    PT_DYNAMIC and reads the DT_NEEDED names through .dynstr. The program
    header of the segment replaces the last PT_NOTE (the notes stay in the
    file and in their section headers) and follows the other PT_LOAD
    entries, which the kernel and the linker expect in address order.
    Returns the names added.
    """
    path = Path(path)
    elf = _Elf(bytearray(path.read_bytes()))
    entries = elf.dynamic()
    values = dict(entries)
    old_strtab_vaddr, old_strsz = values[DT_STRTAB], values[DT_STRSZ]
    strtab_offset = elf.offset_of(old_strtab_vaddr)
    present = {elf.cstring(strtab_offset + v) for t, v in entries if t == DT_NEEDED}
    new = [lib for lib in libraries if lib not in present]
    if not new:
        return []

    strtab = bytearray(elf.data[strtab_offset:strtab_offset + old_strsz])
    added = []
    for lib in new:
        added.append((DT_NEEDED, len(strtab)))
        strtab += lib.encode() + b"\0"

    phdrs = elf.phdrs()
    loads = [p for p in phdrs if p["type"] == PT_LOAD]
    alignment = max([0x1000] + [p["align"] for p in loads])
    seg_vaddr = _align(max(p["vaddr"] + p["memsz"] for p in loads), alignment)
    seg_offset = _align(len(elf.data), alignment)
    dyn_rel = _align(len(strtab), 8)

    positions = [i for i, (t, _) in enumerate(entries) if t == DT_NEEDED]
    at = (positions[0] if positions else 0) if first else (positions[-1] + 1 if positions else 0)
    entries = entries[:at] + added + entries[at:]
    entries = [(t, seg_vaddr if t == DT_STRTAB else len(strtab) if t == DT_STRSZ else v) for t, v in entries]
    dynamic = b"".join(struct.pack(elf.dyn_fmt, t, v) for t, v in entries)
    segment = bytes(strtab) + b"\0" * (dyn_rel - len(strtab)) + dynamic

    notes = [i for i, p in enumerate(phdrs) if p["type"] == PT_NOTE]
    if not notes:
        raise FixupError(f"{path.name}: no PT_NOTE program header to reuse for the new segment")
    del phdrs[notes[-1]]
    last_load = max(i for i, p in enumerate(phdrs) if p["type"] == PT_LOAD)
    phdrs.insert(last_load + 1, {"type": PT_LOAD, "flags": PF_R | PF_W, "offset": seg_offset,
                                 "vaddr": seg_vaddr, "paddr": seg_vaddr, "filesz": len(segment),
                                 "memsz": len(segment), "align": alignment})
    for ph in phdrs:
        if ph["type"] == PT_DYNAMIC:
            ph.update(offset=seg_offset + dyn_rel, vaddr=seg_vaddr + dyn_rel, paddr=seg_vaddr + dyn_rel,
                      filesz=len(dynamic), memsz=len(dynamic))
    elf.write_phdrs(phdrs)

    moved = set()
    for index, section in enumerate(elf.sections()):
        if section["type"] == SHT_DYNAMIC:
            section.update(offset=seg_offset + dyn_rel, addr=seg_vaddr + dyn_rel, size=len(dynamic))
        elif section["type"] == SHT_STRTAB and section["addr"] == old_strtab_vaddr and old_strtab_vaddr:
            section.update(offset=seg_offset, addr=seg_vaddr, size=len(strtab))
        else:
            continue
        moved.add(section["type"])
        elf.write_section(index, section)
    if moved != {SHT_DYNAMIC, SHT_STRTAB}:
        raise FixupError(f"{path.name}: .dynamic or .dynstr section header not found")

    elf.data += b"\0" * (seg_offset - len(elf.data)) + segment
    path.write_bytes(bytes(elf.data))
    return new


def unversion_imports(path, version):
    """Make the imports bound to a symbol version unversioned (index global).

    For blobs linked against a library that Android 17 builds unversioned for
    the vendor (LLNDK `unversioned: true`, e.g. libnativewindow, version
    LIBNATIVEWINDOW): the build checks the imports against that unversioned
    stub, and at run time an unversioned import binds to the default
    version of the symbol in the real library. Returns the symbols changed.
    """
    path = Path(path)
    elf = _Elf(bytearray(path.read_bytes()))
    sections = elf.sections()
    dynsym = next(s for s in sections if s["type"] == SHT_DYNSYM)
    versym = next((s for s in sections if s["type"] == SHT_GNU_VERSYM), None)
    verneed = next((s for s in sections if s["type"] == SHT_GNU_VERNEED), None)
    if versym is None or verneed is None:
        raise FixupError(f"{path.name}: no symbol versions")
    strings = sections[verneed["link"]]["offset"]
    indexes, need = set(), verneed["offset"]
    for _ in range(verneed["info"]):  # sh_info: number of Verneed entries
        _ver, count, _file, aux, nxt = struct.unpack_from("<HHIII", elf.data, need)
        entry = need + aux
        for _ in range(count):
            _hash, _flags, other, name, aux_next = struct.unpack_from("<IHHII", elf.data, entry)
            if elf.cstring(strings + name) == version:
                indexes.add(other)
            entry += aux_next
        need += nxt
    names = sections[dynsym["link"]]["offset"]
    fmt, name_index, _ = elf.sym
    changed = []
    for i in range(dynsym["size"] // dynsym["entsize"]):
        offset = versym["offset"] + 2 * i
        if struct.unpack_from("<H", elf.data, offset)[0] & 0x7FFF in indexes:
            struct.pack_into("<H", elf.data, offset, VER_NDX_GLOBAL)
            fields = struct.unpack_from(fmt, elf.data, dynsym["offset"] + i * dynsym["entsize"])
            changed.append(elf.cstring(names + fields[name_index]))
    if not changed:
        raise FixupError(f"{path.name}: no import bound to {version}")
    path.write_bytes(bytes(elf.data))
    return changed


def replace_needed(path, old, new):
    """Point the DT_NEEDED entry `old` of an ELF file at `new`, in place.

    As with rename_ndk_platform, the new name must not be longer than the
    old one, so the string is rewritten inside .dynstr and nothing moves.
    The old name must appear once in the file, so no other string that
    shares its bytes changes with it.
    """
    path = Path(path)
    data = bytearray(path.read_bytes())
    if len(new.encode()) > len(old.encode()):
        raise FixupError(f"{path.name}: {new} is longer than {old}")
    if bytes(data).count(old.encode() + b"\0") != 1:
        raise FixupError(f"{path.name}: {old} is not a unique string")
    for offset, name in needed(bytes(data)):
        if name == old:
            data[offset:offset + len(old.encode())] = new.encode() + b"\0" * (len(old.encode()) - len(new.encode()))
            path.write_bytes(bytes(data))
            return [(old, new)]
    raise FixupError(f"{path.name}: no DT_NEEDED {old}")


def binary_patch(path, patches):
    """Overwrite bytes of a blob at fixed file offsets: [(offset, old hex, new hex)].

    Every old value must be there and keep its length, so another build of the
    blob is noticed instead of being corrupted; nothing in the file moves.
    """
    path = Path(path)
    data = bytearray(path.read_bytes())
    for offset, old, new in patches:
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        if len(old) != len(new) or data[offset:offset + len(old)] != old:
            raise FixupError(f"{path.name}: unexpected bytes at {offset:#x}")
        data[offset:offset + len(new)] = new
    path.write_bytes(bytes(data))
    return len(patches)


def regex_replace(path, pattern, replacement):
    """re.sub on a text file; the pattern must match, so a changed file is noticed.

    The file is read and written as bytes (latin-1), so line endings and
    everything the pattern does not match stay as they are.
    """
    path = Path(path)
    text, count = re.subn(pattern, replacement, path.read_bytes().decode("latin-1"), flags=re.M)
    if not count:
        raise FixupError(f"{path.name}: no match for {pattern!r}")
    path.write_bytes(text.encode("latin-1"))
    return count


# --- What the stock files need on Android 17 ---------------------------------

FIXUPS = {
    # KeyMint: Android 14 moved IRemotelyProvisionedComponent out of the
    # keymint AIDL library into android.hardware.security.rkp; keymint-V1
    # does not import it, so the stock service would not load without it.
    "vendor/bin/hw/android.hardware.security.keymint-service-qti": [
        ("add_needed", ["android.hardware.security.rkp-V1-ndk.so"])],
    "vendor/lib64/libqtikeymint.so": [("add_needed", ["android.hardware.security.rkp-V1-ndk.so"])],
    # Camera: SetTaskProfiles had C linkage before Android 14;
    # libprocessgroup_shim (compat/) exports it.
    "vendor/lib64/libcamxcommonutils.so": [("add_needed", ["libprocessgroup_shim.so"])],
    "vendor/lib64/hw/com.qti.chi.override.so": [("add_needed", ["libprocessgroup_shim.so"])],
    "vendor/lib64/libmialgoengine.so": [("add_needed", ["libprocessgroup_shim.so"])],
    # GraphicBuffer: the blobs allocate the Android 12 size (mov w0, #0x100;
    # bl operator new) and run the libui constructor, which since Android 16
    # writes a DependencyMonitor far past it. The allocations become 0x1000
    # bytes (mov w0, #0x1000); libui_shim (compat/) is built with the blobs and
    # checks that size against the Android 17 headers. Each offset is followed
    # by the call of operator new and then of a GraphicBuffer constructor; the
    # other "mov w0, #0x100" of libmis_plugin_vidhance (0x279b0, with a movk to
    # 0x20100) is a constant and stays.
    **{f"vendor/lib64/{lib}": [("binary_patch", [(offset, "00208052", "00008252") for offset in offsets]),
                               ("add_needed", ["libui_shim.so"])]
       for lib, offsets in (("libcom.xiaomi.grallocutils.so", (0x2100, 0x2228, 0x2488)),
                            ("libgpu_tonemapper.so", (0xbc38,)),
                            ("libmis_plugin_vidhance.so", (0x14130, 0x21b98, 0x222fc)))},
    # HyperOS camera app: the JNI libraries connect a Surface through slot 43
    # of the Android 15 vtable of android::Surface, connect(int,
    # sp<IProducerListener>, bool); on Android 17 they call slot 23,
    # connect(int) (ldr x8, [x8, #0x158] -> [x8, #0xb8]). libgui_shim
    # (compat/) checks that slot when it loads and exports the
    # BnProducerListener::onBufferDetached(int) of Android 15.
    #
    # MiCamAlgoInterfaceJNI.init of libcamera_algoup_jni first tries the old
    # engine interface (Jni_Init_V10): it loads /vendor/lib64/libmialgoengine.so
    # through the sphal namespace and calls dlsym("MI_open_lib") without a
    # NULL check. Only when that load fails (returns -1) does it take the
    # interface of this engine (Jni_Init_V11: miOpenLib of
    # /system_ext/lib64/libmicampostproc_client.so and IMiPostProcService).
    # The stock libmialgoengine has no MI_open_lib; on stock the load is denied
    # (priv_app may not map vendor_file), so V11 always runs. Without that
    # denial the app called address 0. "bl Jni_Init_V10" at 0xa784 becomes
    # "mov w0, #-1", so init goes straight to V11 with its own arguments.
    **{f"system_ext/lib64/{lib}": [("binary_patch", patches), ("add_needed", ["libgui_shim.so"])]
       for lib, patches in (("libcamera_algoup_jni.xiaomi.so", [(0x8234, "08ad40f9", "085d40f9"),
                                                                 (0xa784, "81110094", "00008012")]),
                            ("libcamera_mianode_jni.xiaomi.so", [(0x107cc, "08ad40f9", "085d40f9")]))},
    # DPM: hardware::Parcel::setData(const uint8_t*, size_t) left libhidlbase
    # after Android 12; libhidlbase_shim (compat/) exports it.
    "vendor/lib64/vendor.libdpmframework.so": [("add_needed", ["libhidlbase_shim.so"])],
    # Vibrator HAL of HyperOS: its IVibrator starts threads of objects no
    # sp<> owns yet, which the Android 17 Thread::run aborts on;
    # libutils_thread_shim (compat/), first in the DT_NEEDED, runs them as
    # Android 12 did.
    "vendor/bin/hw/vendor.xiaomi.hardware.vibratorfeature.service": [
        ("add_needed", ["libutils_thread_shim.so"], True)],
    # Camera: libnativewindow is unversioned for the vendor on Android 17.
    **{f"vendor/lib64/{lib}": [("unversion_imports", "LIBNATIVEWINDOW")]
       for lib in ("libMiVideoFilter.so", "libTrueSight.so", "libalAILDC.so", "libalLDC.so", "libalhLDC.so")},
    # XML the build checks with xmllint: a broken declaration and unquoted
    # numeric attributes in the stock camera tuning files.
    **{f"vendor/etc/camera/{xml}": [("regex_replace", r"^<\?xml=version=", "<?xml version=")]
       for xml in ("mondrian_motiontuning.xml", "mondrian_enhance_motiontuning.xml")},
    "vendor/etc/camera/pureView_parameter.xml": [("regex_replace", r'(<\w+ \w+)=([0-9]+)>', r'\1="\2">')],
    # Codec list: AOSP declares its software codecs itself (media swcodec
    # APEX); these Xiaomi copies are not installed, and an Include of a
    # missing file fails the parse of the codec list.
    # Display: HWPeripheralDRM writes every non-zero brightness to Xiaomi's
    # /sys/class/mi_display/disp-DSI-0/brightness_clone (maximum 16383), which
    # only the MIUI software carries to the panel, so the screen stayed black
    # after unlocking and the brightness did not change. InitBrightnessFd now
    # builds the mi_display directory from the "panel%d-backlight" format
    # (0xbbea8 takes the two instructions of 0xbbe78, same code page), and
    # "brightness_clone"/"max_brightness_clone" are cut to "brightness"/
    # "max_brightness": the library reads and writes panel0-backlight (4095).
    "vendor/lib64/libsdmcore.so": [("binary_patch", [
        (0x2c94f, "5f636c6f6e6500", "00000000000000"),
        (0x2f5ee, "5f636c6f6e6500", "00000000000000"),
        (0xbbea8, "63fbfff063bc2a91", "a3fbfff063cc3891"),
    ])],
    # Display device config of the panel (mondrian): highBrightnessMode lost
    # thermalStatusLimit in the Android 17 schema (display-device-config.xsd);
    # the parser would skip it, it is dropped so the file matches the schema.
    "product/etc/displayconfig/display_id_4630946545580055170.xml": [
        ("regex_replace", r"^[ \t]*<thermalStatusLimit>\w+</thermalStatusLimit>[ \t]*\r?\n", "")],
    # Snapdragon color (STC) libraries of the composer: the QDCM stage alone.
    # It loads the panel calibration (qdcm_calib_data_<panel>.json) through
    # libqdcm-json-mode-parser and gives the color modes and render intents
    # to SurfaceFlinger. The stock second stage, libmi-stc-HW-modulate, links
    # the MIUI eye-care and XML libraries of the excluded vendor.xiaomi
    # display feature stack and is not shipped.
    "vendor/etc/snapdragon_color_libs_config.xml": [
        ("regex_replace",
         r"^[ \t]*<Library>\n[ \t]*<Name>libmi-stc-HW-modulate\.so</Name>\n"
         r"[ \t]*<ProcessingOrder>2</ProcessingOrder>\n[ \t]*</Library>\n", "")],
    "vendor/etc/media_codecs_cape.xml": [
        ("regex_replace", r'^[ \t]*<Include href="media_codecs_google_(audio|c2|telephony)\.xml" ?/>\r?\n', "")],
    # Volume curves of HyperOS for the AOSP 17 default engine (mondrian's
    # audio_policy_engine_configuration.xml). The engine knows five device
    # categories (Volume.h: headset, speaker, earpiece, external media, hearing
    # aid); the USB, A2DP and *_CE curves are read only by the MIUI audio
    # policy and would each be skipped with an error, so they are dropped.
    # USB and Bluetooth headsets use the headset curves on Android 17.
    "vendor/etc/audio_policy_engine_stream_volumes.xml": [
        ("regex_replace",
         r'^[ \t]*<volume deviceCategory="DEVICE_CATEGORY_(?:USB|A2DP|HEADSET_CE|USB_CE|A2DP_CE)"'
         r'(?:\s+ref="\w+"\s*/>|\s*>[\s\S]*?</volume>)[ \t]*\r?\n', "")],
    # tinyxml2: the Android 12 build (libtxml2v31, Android.bp) instead of the
    # Android 17 one, whose XMLDocument is bigger than the blobs reserve.
    **{entry: [("replace_needed", "libtinyxml2.so", "libtxml2v31.so")]
       for entry in (
           "vendor/bin/hw/vendor.qti.camera.provider@2.7-service_64",
           "vendor/lib64/camx.provider@2.4-legacy.so",
           "vendor/lib64/camx.provider@2.5-legacy.so",
           "vendor/lib64/camx.provider@2.6-legacy.so",
           "vendor/lib64/camx.provider@2.7-legacy.so",
           "vendor/lib64/com.qti.feature2.anchorsync.so",
           "vendor/lib64/libaudiocloudctrl.so",
           "vendor/lib64/libdpps.so",
           "vendor/lib64/liblearningmodule.so",
           "vendor/lib64/libsnapdragoncolor-manager.so",
       )},
    # libaudioroute: the Android 12 build (libaroute_v31), whose struct
    # mixer_state matches what libaudioroute_ext fills in.
    **{entry: [("replace_needed", "libaudioroute.so", "libaroute_v31.so")]
       for entry in (
           "vendor/lib64/libagm.so",
           "vendor/lib64/libar-pal.so",
           "vendor/lib64/libaudioroute_ext.so",
           "vendor/lib64/libmcs.so",
           "vendor/lib64/libmmhardware.so",
       )},
    # libstagefright_foundation: the Android 12 build (libsfoundation_v31),
    # whose AHandler is the size the handlers of these blobs derive from. With
    # the Android 17 one, mfp-daemon locks a Mutex inside the subclass fields of
    # FodEngineCore, and the ALooper threads of the Dolby effect (QdspDriver
    # EventHandler in the audio service) and of the Dolby service
    # (DolbyManagerService EventHandler) spin at 100% CPU without delivering a
    # message, so no Dolby parameter reaches the DSP. The same happens to the
    # AudioDevice EventHandler of the primary audio HAL, which posts the
    # spatial audio direction and state to the ADSP.
    **{entry: [("replace_needed", "libstagefright_foundation.so", "libsfoundation_v31.so")]
       for entry in (
           "vendor/bin/hw/mfp-daemon",
           "vendor/lib64/hw/audio.primary.taro.so",
           "vendor/lib64/libdlbdsservice.so",
           "vendor/lib64/soundfx/libhwdap.so",
       )},
}

_OPERATIONS = {"add_needed": add_needed, "unversion_imports": unversion_imports,
               "replace_needed": replace_needed, "binary_patch": binary_patch,
               "regex_replace": regex_replace}


def apply(entry, path):
    """Run the FIXUPS of a list entry (e.g. vendor/lib64/libfoo.so) on its copy."""
    done = []
    for name, *args in FIXUPS.get(entry, []):
        result = _OPERATIONS[name](path, *args)
        done.append({"fixup": name, "args": args, "result": result})
    return done
