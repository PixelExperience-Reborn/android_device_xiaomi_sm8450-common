# SPDX-License-Identifier: Apache-2.0
"""System font: MiSans of the stock China HyperOS as sans-serif.

- fonts/fonts_customization.xml replaces the sans-serif family of fonts.xml
  (an OEM named family overrides the system one, FontListParser) with the
  MiSans faces of the stock sans-serif family; their files are listed from
  the stock product partition, with their hashes.
- It keeps every named family and alias of vendor/aosp, whose file it
  replaces: the device product copies it first, and the first copy of a
  destination wins.
- The interface fonts of the framework and of Settings point to it.
"""
import os
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "fonts/fonts_customization.xml"
VENDOR_AOSP = next((p for p in (Path(os.environ.get("PE_VENDOR_AOSP", "/nonexistent")), ROOT.parent / "vendor_aosp",
                                ROOT.parents[1] / "aosp") if (p / "fonts/fonts_customization.xml").is_file()), None)
MONDRIAN = next((p for p in (ROOT.parent / "android_device_xiaomi_mondrian", ROOT.parent / "mondrian")
                 if p.is_dir()), None)
# Weight -> wght of the stock sans-serif families (system_ext/etc/hyper_fonts.xml).
STOCK_WGHT = {100: 150, 200: 200, 300: 250, 350: 305, 400: 330, 500: 380, 600: 450, 700: 450, 800: 520,
              900: 630, 950: 700}


def named(root):
    families = {e.get("name") for e in root if e.tag in ("family", "family-list")}
    aliases = {(e.get("name"), e.get("to"), e.get("weight")) for e in root if e.tag == "alias"}
    return families, aliases


class FontsTest(unittest.TestCase):
    root = ET.parse(FONTS).getroot()

    def sans_serif(self):
        lists = [e for e in self.root if e.tag == "family-list" and e.get("name") == "sans-serif"]
        self.assertEqual(len(lists), 1)
        self.assertEqual(lists[0].get("customizationType"), "new-named-family")
        return lists[0]

    def test_sans_serif_is_misans_from_the_stock_product_partition(self):
        listed = {line.split("|")[0] for line in (ROOT / "proprietary-files.txt").read_text().splitlines()
                  if line and not line.startswith("#")}
        families = self.sans_serif().findall("family")
        files = [f.findall("font")[0].text.strip() for f in families]
        self.assertEqual(files[0], "MiSansVF.ttf")
        for family in families:
            # A family inside a family-list takes no lang/variant (FontListParser throws).
            self.assertEqual(family.attrib, {})
            for font in family.findall("font"):
                with self.subTest(file=font.text.strip(), weight=font.get("weight")):
                    self.assertIn(f"product/fonts/{font.text.strip()}", listed)
                    axis = font.find("axis")
                    self.assertEqual(axis.get("tag"), "wght")
                    self.assertEqual(int(axis.get("stylevalue")), STOCK_WGHT[int(font.get("weight"))])
            self.assertEqual(sorted(int(f.get("weight")) for f in family.findall("font")), sorted(STOCK_WGHT))

    def test_installed_in_place_of_the_vendor_aosp_file(self):
        common = (ROOT / "common.mk").read_text()
        self.assertIn("device/xiaomi/sm8450-common/fonts/fonts_customization.xml:"
                      "$(TARGET_COPY_OUT_PRODUCT)/etc/fonts_customization.xml", common)

    @unittest.skipUnless(MONDRIAN, "needs the mondrian tree")
    def test_device_tree_comes_before_vendor_aosp(self):
        product = (MONDRIAN / "aosp_mondrian.mk").read_text()
        self.assertLess(product.index("device/xiaomi/mondrian/device.mk"), product.index("vendor/aosp/config/"))
        self.assertIn("device/xiaomi/sm8450-common/common.mk", (MONDRIAN / "device.mk").read_text())

    @unittest.skipUnless(VENDOR_AOSP, "needs vendor/aosp (PE_VENDOR_AOSP)")
    def test_keeps_the_families_of_vendor_aosp(self):
        families, aliases = named(ET.parse(VENDOR_AOSP / "fonts/fonts_customization.xml").getroot())
        ours, our_aliases = named(self.root)
        self.assertLessEqual(families, ours)
        self.assertLessEqual(aliases, our_aliases)
        self.assertNotIn("sans-serif", families)

    def test_interface_fonts_are_the_system_font(self):
        framework = (ROOT / "overlay/FrameworksResSm8450/res/values/config.xml").read_text()
        for name, value in (("config_headlineFontFamily", "sans-serif"),
                            ("config_headlineFontFamilyMedium", "sans-serif-medium"),
                            ("config_bodyFontFamily", "sans-serif"),
                            ("config_bodyFontFamilyMedium", "sans-serif-medium"),
                            ("config_clockFontFamily", "sans-serif")):
            self.assertRegex(framework, rf'<string name="{name}" translatable="false">{re.escape(value)}</string>')
        settings = (ROOT / "overlay/SettingsResSm8450/res/values-v31/config.xml").read_text()
        self.assertIn('<string name="settingslib_config_headlineFontFamily" translatable="false">sans-serif</string>',
                      settings)


if __name__ == "__main__":
    unittest.main()
