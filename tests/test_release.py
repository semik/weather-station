import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools import release


class ReleaseTests(unittest.TestCase):
    config = 'version: "1.3.2"\n'
    entry = '## 1.3.2\n\n- Current change\n'

    def test_release_notes_use_only_matching_section(self):
        log = "# Changelog\n\n## Unreleased\nFuture\n" + self.entry + "## 1.3.1\nOlder\n"
        notes = release.release_notes("v1.3.2", self.config, log)
        self.assertIn("- Current change", notes)
        self.assertIn("/blob/v1.3.2/docs/espink.md", notes)
        self.assertNotIn("Future", notes)
        self.assertNotIn("Older", notes)

    def test_invalid_release_metadata(self):
        for tag in ("1.3.2", "v1.3", "v1.3.2-rc1", "v1.03.2", "v1.3.3"):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                release.release_notes(tag, self.config, self.entry)
        for log in ("## 1.3.20\nOther", "## 1.3.2\n", self.entry * 2):
            with self.subTest(log=log), self.assertRaises(ValueError):
                release.release_notes("v1.3.2", self.config, log)

    def test_release_archives(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "output"
            out.mkdir()
            update = b"example firmware"
            (out / "espink-v36.bin").write_bytes(bytes(0x10000) + update)
            (out / "espink-v36-app.bin").write_bytes(update)
            (out / "espink-original.bin").write_bytes(b"private")
            (root / "options.json").write_text("private")
            for name in release.package.project + ["app/renderer/fonts/OFL.txt"]:
                dest = root / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes((release.ROOT / name).read_bytes())
            (root / "firmware/include/secrets.h").write_text("private")
            dist = root / "dist"
            with patch.object(release, "ROOT", root), patch.object(release, "include_arduino"):
                release.build_release(dist, "Notes", root)
                (out / "espink-v36-app.bin").write_bytes(b"mismatch")
                with self.assertRaisesRegex(ValueError, "0x10000"):
                    release.build_release(root / "bad", "Notes", root)
            self.assertEqual((dist / "notes.md").read_text(), "Notes")
            checksums = (dist / "SHA256SUMS").read_text().splitlines()
            self.assertEqual(len(checksums), 2)
            for entry in checksums:
                digest, filename = entry.split()
                self.assertEqual(hashlib.sha256((dist / filename).read_bytes()).hexdigest(), digest)
            with ZipFile(dist / "weather-station-ha.zip") as z:
                self.assertIn("weather_station/config.yaml", z.namelist())
                self.assertFalse(any(n.endswith((".bin", "options.json")) for n in z.namelist()))
            with ZipFile(dist / "weather-station-firmware.zip") as z:
                prefix = "weather-station-firmware/"
                files = {n.removeprefix(prefix) for n in z.namelist()}
                self.assertEqual({n for n in files if n.endswith(".bin")},
                                 {"espink-v36.bin", "espink-v36-app.bin"})
                self.assertTrue({"README.md", "requirements.txt", "provision.py", "monitor.py",
                                 "LICENSE", "THIRD_PARTY_NOTICES.md", "LICENSES/OFL.txt",
                                 "source/firmware/platformio.ini", "source/tools/merge.py"} <= files)
                self.assertFalse(any(n.endswith(("secrets.h", "options.json")) for n in files))
