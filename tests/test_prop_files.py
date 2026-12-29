#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The .prop files end up word for word in build.prop: only short section
headers and sorted keys, the reasons in docs/PROPERTIES.md."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROP_FILES = sorted(ROOT.glob("*.prop"))
HEADER = re.compile(r"# [A-Z][A-Za-z0-9 ,/+()-]{0,39}")
KEY = re.compile(r"[A-Za-z0-9_.\-]+")


def sections(path):
    """[(header, [(key, value), ...]), ...] of a .prop file; asserts the layout."""
    result, blank = [], True
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        where = f"{path.name}:{number}"
        if not line:
            blank = True
            continue
        if line.startswith("#"):
            if not blank or not HEADER.fullmatch(line):
                raise AssertionError(f"{where}: only a one-line '# Section' header after a blank line")
            result.append((line[2:], []))
        else:
            if not result or "=" not in line:
                raise AssertionError(f"{where}: key=value under a section header")
            key, value = line.split("=", 1)
            if not KEY.fullmatch(key) or line != line.strip():
                raise AssertionError(f"{where}: malformed key")
            result[-1][1].append((key, value))
        blank = False
    return result


class PropFilesTest(unittest.TestCase):
    def test_there_are_prop_files(self):
        self.assertTrue(PROP_FILES)

    def test_layout(self):
        for path in PROP_FILES:
            with self.subTest(path.name):
                parsed = sections(path)
                self.assertTrue(parsed)
                headers = [header for header, _ in parsed]
                self.assertEqual(len(headers), len(set(headers)))
                keys = []
                for header, props in parsed:
                    self.assertTrue(props, header)
                    names = [key for key, _ in props]
                    self.assertEqual(names, sorted(names), header)
                    keys += names
                self.assertEqual(len(keys), len(set(keys)))

    def test_documented(self):
        self.assertTrue((ROOT / "docs/PROPERTIES.md").is_file())


if __name__ == "__main__":
    unittest.main()
