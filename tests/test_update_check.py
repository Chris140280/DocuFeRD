"""Prueft die Update-Erkennung (Versionsvergleich und Release-Parsing).

Nur fuer Entwicklung/Verifikation - kein Teil der Anwendung.
SPDX-License-Identifier: MIT
Copyright (c) 2025 CHFDev - Christian Franke
"""

import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docuferd import __version__  # noqa: E402
from docuferd.update import (  # noqa: E402
    RELEASES_API_URL,
    check_for_update,
    is_newer,
    parse_version,
)


class VersionTest(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(parse_version("1.2.3"), (1, 2, 3))
        self.assertEqual(parse_version("v1.2.3"), (1, 2, 3))
        self.assertEqual(parse_version("1.2"), (1, 2))
        self.assertEqual(parse_version("1.2.0-beta"), (1, 2, 0))
        self.assertEqual(parse_version(""), (0,))

    def test_is_newer(self):
        self.assertTrue(is_newer("1.1.0", "1.0.0"))
        self.assertTrue(is_newer("v2.0", "1.9.9"))
        self.assertFalse(is_newer("1.0.0", "1.0.0"))
        self.assertFalse(is_newer("1.0", "1.0.0"))
        self.assertFalse(is_newer("0.9", "1.0.0"))


def fake_urlopen(payload: dict, status: int = 200):
    body = json.dumps(payload).encode("utf-8")

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    return Resp(body)


class CheckTest(unittest.TestCase):
    NEWER = {
        "tag_name": "v9.9.9",
        "body": "Neuerungen",
        "assets": [
            {"name": "source.zip", "browser_download_url": "https://x/src.zip"},
            {"name": "DocuFeRD-Setup-9.9.9.exe",
             "browser_download_url": "https://x/setup.exe"},
        ],
    }

    def test_update_found(self):
        with patch("urllib.request.urlopen",
                   return_value=fake_urlopen(self.NEWER)):
            info = check_for_update(timeout=1)
        self.assertIsNotNone(info)
        self.assertEqual(info.latest_version, "9.9.9")
        self.assertEqual(info.current_version, __version__)
        self.assertEqual(info.asset_url, "https://x/setup.exe")
        self.assertIn("Neuerungen", info.release_notes)

    def test_no_update_when_current(self):
        with patch("urllib.request.urlopen",
                   return_value=fake_urlopen({"tag_name": f"v{__version__}",
                                              "assets": []})):
            self.assertIsNone(check_for_update(timeout=1))

    def test_none_on_network_error(self):
        with patch("urllib.request.urlopen", side_effect=OSError("offline")):
            self.assertIsNone(check_for_update(timeout=1))

    def test_none_on_bad_json(self):
        with patch("urllib.request.urlopen",
                   return_value=fake_urlopen({"tag_name": "v9.9.9"}) and
                   type("R", (), {"read": staticmethod(lambda: b"{bad"),
                                  "__enter__": lambda s: s,
                                  "__exit__": lambda s, *a: False})()):
            self.assertIsNone(check_for_update(timeout=1))


def main():
    unittest.main(verbosity=2)


if __name__ == "__main__":
    main()
