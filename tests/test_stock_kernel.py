# SPDX-License-Identifier: Apache-2.0
"""tools/stock_kernel.py: the stock kernel layout from the OTA images.

The LZ4 legacy decoder and the cpio reader are checked against the lz4 tool
and synthetic archives, the partial update edit of the DTBO table against
synthetic device trees; with the stock images (MONDRIAN_STOCK_IMAGES) the
whole layout is checked against what the stock vendor_boot holds, and the
stock dtbo.img (also next to MONDRIAN_STOCK_FS) gets partial update in the
three timings of the mondrian panel and nowhere else.
"""
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import stock_kernel  # noqa: E402

IMAGES = next((p for p in (Path(os.environ.get("MONDRIAN_STOCK_IMAGES", "/nonexistent")), Path("/home/user/fw/images"))
               if (p / "vendor_boot.img").is_file()), None)
STOCK_DTBO = next((p for p in (Path(os.environ.get("MONDRIAN_STOCK_IMAGES", "/nonexistent")) / "dtbo.img",
                               Path(os.environ.get("MONDRIAN_STOCK_FS", "/nonexistent")).parent / "images/dtbo.img")
                   if p.is_file()), None)
PANEL = "qcom,mdss_dsi_m11a_42_02_0a_dsc_cmd"
ALIGN = struct.pack(">6I", 1440, 32, 1440, 32, 1440, 32)


def fdt(root):
    """A flattened device tree of (name, {prop: bytes}, [children]) nodes."""
    strings = bytearray()
    offsets = {}

    def node(name, props, children):
        out = struct.pack(">I", 1) + stock_kernel._pad4(name.encode() + b"\0")
        for key, value in props.items():
            if key not in offsets:
                offsets[key] = len(strings)
                strings.extend(key.encode() + b"\0")
            out += struct.pack(">III", 3, len(value), offsets[key]) + stock_kernel._pad4(value)
        for child in children:
            out += node(*child)
        return out + struct.pack(">I", 2)

    body = node(*root) + struct.pack(">I", 9)
    rsvmap = bytes(16)
    off_struct = 40 + len(rsvmap)
    off_strings = off_struct + len(body)
    total = off_strings + len(strings)
    return struct.pack(">10I", 0xD00DFEED, total, off_struct, off_strings, 40, 17, 16, 0, len(strings),
                       len(body)) + rsvmap + body + bytes(strings)


def fdt_props(blob):
    """{node path: {prop: bytes}} of a flattened device tree."""
    off_struct, off_strings = struct.unpack_from(">II", blob, 8)
    size_struct, = struct.unpack_from(">I", blob, 36)
    data = blob[off_struct:off_struct + size_struct]
    tree, path, i = {}, [], 0
    while True:
        token, = struct.unpack_from(">I", data, i)
        if token == 1:
            end = data.index(b"\0", i + 4)
            path.append(data[i + 4:end].decode())
            tree["/".join(path)] = {}
            i = (end + 4) // 4 * 4
        elif token == 2:
            path.pop()
            i += 4
        elif token == 3:
            length, nameoff = struct.unpack_from(">II", blob, off_struct + i + 4)
            name = blob[off_strings + nameoff:blob.index(b"\0", off_strings + nameoff)].decode()
            tree["/".join(path)][name] = data[i + 12:i + 12 + length]
            i += 12 + length + (-length % 4)
        elif token == 9:
            return tree
        else:
            i += 4


def panel(name, timings=2, extra=None):
    nodes = [(f"timing@{k}", dict({"qcom,mdss-dsi-panel-framerate": struct.pack(">I", 60)}, **(extra or {})), [])
             for k in range(timings)]
    return (name, {"qcom,mdss-dsi-panel-name": b"panel\0"}, [("qcom,mdss-dsi-display-timings", {}, nodes)])


def overlay(*panels):
    return fdt(("", {}, [
        ("fragment@0", {"target": struct.pack(">I", 1)}, [("__overlay__", {}, list(panels))]),
        ("__local_fixups__", {}, [("fragment@0", {}, [("__overlay__", {}, [panel(PANEL, 1)])])]),
    ]))


def dtbo(*blobs):
    header_size, count = 32, len(blobs)
    first = header_size + 32 * count
    out = bytearray(struct.pack(">8I", 0xD7B7AB1E, 0, header_size, 32, count, header_size, 4096, 0))
    at = first
    for k, blob in enumerate(blobs):
        out += struct.pack(">8I", len(blob), at, k, 0, 0, 0, 0, 0)
        at += len(blob)
    for blob in blobs:
        out += blob
    struct.pack_into(">I", out, 4, len(out))
    return bytes(out)


def cpio(entries):
    out = bytearray()
    for name, body, mode in entries + [("TRAILER!!!", b"", 0)]:
        name_bytes = name.encode() + b"\0"
        fields = [0, mode, 0, 0, 1, 0, len(body), 0, 0, 0, 0, len(name_bytes), 0]
        out += b"070701" + b"".join(b"%08X" % f for f in fields) + name_bytes
        out += b"\0" * (-len(out) % 4) + body
        out += b"\0" * (-len(out) % 4)
    return bytes(out)


class StockKernelTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("lz4"), "needs the lz4 tool")
    def test_lz4_legacy_matches_the_lz4_tool(self):
        payload = (b"lib/modules/foo.ko\0" * 5000) + os.urandom(70000) + bytes(300000) + b"tail" * 999
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw"
            raw.write_bytes(payload)
            for level in ("-1", "-9"):
                packed = subprocess.run(["lz4", "-l", level, "-c", str(raw)], check=True,
                                        capture_output=True).stdout
                self.assertEqual(stock_kernel.lz4_legacy(packed), payload, level)

    def test_cpio_keeps_regular_files_only(self):
        archive = cpio([("lib", b"", 0o040755), ("lib/modules/a.ko", b"A" * 5, 0o100644),
                        ("lib/modules/modules.load", b"a.ko\n", 0o100644), ("init", b"x", 0o120777)])
        files = stock_kernel.cpio_files(archive + bytes(8) + cpio([("first_stage.prop", b"p", 0o100644)]))
        self.assertEqual(files, {"lib/modules/a.ko": b"A" * 5, "lib/modules/modules.load": b"a.ko\n",
                                 "first_stage.prop": b"p"})

    def test_dtbo_table_drops_the_padding(self):
        with tempfile.TemporaryDirectory() as tmp:
            dtbo = Path(tmp) / "dtbo.img"
            table = struct.pack(">II", 0xD7B7AB1E, 64) + bytes(56)
            dtbo.write_bytes(table + bytes(4096) + b"AVBf")
            self.assertEqual(stock_kernel.dtbo_table(dtbo), table)

    def test_partial_update_in_the_timings_of_the_listed_panel(self):
        blob, timings = stock_kernel.fdt_add_partial_update(overlay(panel(PANEL, 3), panel("qcom,other", 2)))
        self.assertEqual(timings, 3)
        tree = fdt_props(blob)
        base = f"/fragment@0/__overlay__/{PANEL}/qcom,mdss-dsi-display-timings"
        for k in range(3):
            props = tree[f"{base}/timing@{k}"]
            self.assertEqual(props["qcom,partial-update-enabled"], b"single_roi\0")
            self.assertEqual(props["qcom,panel-roi-alignment"], ALIGN)
            self.assertEqual(props["qcom,mdss-dsi-panel-framerate"], struct.pack(">I", 60))
        for path, props in tree.items():
            if "qcom,other" in path or "__local_fixups__" in path:
                self.assertNotIn("qcom,partial-update-enabled", props, path)
        self.assertEqual(struct.unpack_from(">I", blob, 4)[0], len(blob))

    def test_partial_update_replaces_earlier_values(self):
        stale = {"qcom,partial-update-enabled": b"dual_roi\0", "qcom,panel-roi-alignment": bytes(24)}
        blob, timings = stock_kernel.fdt_add_partial_update(overlay(panel(PANEL, 1, stale)))
        self.assertEqual(timings, 1)
        props = fdt_props(blob)[f"/fragment@0/__overlay__/{PANEL}/qcom,mdss-dsi-display-timings/timing@0"]
        self.assertEqual(props["qcom,partial-update-enabled"], b"single_roi\0")
        self.assertEqual(props["qcom,panel-roi-alignment"], ALIGN)
        self.assertEqual(stock_kernel.fdt_add_partial_update(blob), (blob, 1))

    def test_partial_update_leaves_other_trees_alone(self):
        blob = overlay(panel("qcom,other", 2))
        self.assertEqual(stock_kernel.fdt_add_partial_update(blob), (blob, 0))
        table = dtbo(blob)
        self.assertEqual(stock_kernel.dtbo_add_partial_update(table), (table, 0))

    def test_dtbo_table_rebuilt_around_the_edited_overlay(self):
        first, second, third = overlay(panel("qcom,a")), overlay(panel(PANEL, 2)), overlay(panel("qcom,b"))
        table, timings = stock_kernel.dtbo_add_partial_update(dtbo(first, second, third))
        self.assertEqual(timings, 2)
        magic, total, _, _, count, entries = struct.unpack_from(">6I", table, 0)
        self.assertEqual((magic, total, count), (0xD7B7AB1E, len(table), 3))
        blobs = []
        at = entries + 32 * count
        for k in range(count):
            size, offset = struct.unpack_from(">II", table, entries + 32 * k)
            self.assertEqual(offset, at)
            blobs.append(table[offset:offset + size])
            at += size
        self.assertEqual(at, total)
        self.assertEqual((blobs[0], blobs[2]), (first, third))
        self.assertEqual(blobs[1], stock_kernel.fdt_add_partial_update(second)[0])

    @unittest.skipUnless(STOCK_DTBO, "needs the stock dtbo.img")
    def test_partial_update_in_the_stock_dtbo(self):
        stock = stock_kernel.dtbo_table(STOCK_DTBO)
        table, timings = stock_kernel.dtbo_add_partial_update(stock)
        self.assertEqual(timings, 3)
        count, entries = struct.unpack_from(">II", stock, 16)
        changed = []
        for k in range(count):
            old = struct.unpack_from(">II", stock, entries + 32 * k)
            new = struct.unpack_from(">II", table, entries + 32 * k)
            if stock[old[1]:old[1] + old[0]] != table[new[1]:new[1] + new[0]]:
                changed.append(k)
                tree = fdt_props(table[new[1]:new[1] + new[0]])
                edited = [p for p, props in tree.items() if "qcom,panel-roi-alignment" in props]
                self.assertEqual(len(edited), 3)
                for path in edited:
                    self.assertRegex(path, rf"^/fragment@\d+/__overlay__/{PANEL}/"
                                           r"qcom,mdss-dsi-display-timings/timing@[012]$")
                    self.assertEqual(tree[path]["qcom,panel-roi-alignment"], ALIGN)
        self.assertEqual(len(changed), 1)

    @unittest.skipUnless(IMAGES and shutil.which("fsck.erofs"), "needs the stock images and fsck.erofs")
    def test_layout_from_the_stock_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            info = stock_kernel.extract(IMAGES, Path(tmp) / "kernel")
            out = Path(tmp) / "kernel"
            self.assertRegex(info["kernel_release"], r"^5\.10\.236-android12-9-")
            self.assertEqual(info["vendor_ramdisk_modules"], 354)
            self.assertEqual(info["vendor_dlkm_modules"], 309)
            self.assertEqual(info["partial_update_timings"], 3)
            self.assertEqual((out / "Image").read_bytes()[56:60], b"ARM\x64")
            self.assertEqual((out / "dtbs/stock.dtb").read_bytes()[:4], bytes.fromhex("d00dfeed"))
            for module in ("q6_pdr_dlkm.ko", "adsp_loader_dlkm.ko"):
                self.assertTrue((out / "vendor_dlkm" / module).is_file())


if __name__ == "__main__":
    unittest.main()
