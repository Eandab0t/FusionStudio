import errno
import json
import shutil
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import engine
from manager import failure_advice


class Reliability(unittest.TestCase):
    def test_content_cache_survives_rename_without_reusing_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "first.wav"
            with wave.open(str(first), "wb") as output:
                output.setparams((1, 2, 12000, 0, "NONE", ""))
                output.writeframes(bytes(12000))
            with patch.object(engine, "CACHE", root / "cache"):
                before = engine.analyze(first)
                moved = first.rename(root / "moved.wav")
                with patch.object(engine.sp, "check_output", side_effect=AssertionError("cache missed")):
                    after = engine.analyze(moved)
                self.assertEqual(before["bpm"], after["bpm"])
                self.assertEqual(after["path"], str(moved))
                self.assertEqual(after["title"], "moved")
                other = root / "other" / moved.name
                other.parent.mkdir()
                shutil.copyfile(moved, other)
                self.assertEqual(engine.fingerprint(other), engine.fingerprint(moved))
                with other.open("r+b") as file:
                    file.seek(-1, 2)
                    file.write(b"x")
                self.assertNotEqual(engine.fingerprint(other), engine.fingerprint(moved))

    def test_migration_and_failed_atomic_write_preserve_original(self):
        with tempfile.TemporaryDirectory() as directory:
            old = Path(directory) / "mix.fusion"
            source = {"version": 1, "clips": [{"start": 12.5}], "future_extension": {"opaque": True}}
            original = json.dumps(source)
            old.write_text(original)
            project = engine.migrate_project(source)
            self.assertEqual(project, {**source, "version": 2})
            self.assertEqual(old.read_text(), original)
            with patch.object(engine.os, "replace", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    engine.save_project(old, project)
            self.assertEqual(old.read_text(), original)
            self.assertEqual(len(list(old.parent.iterdir())), 2)
            engine.save_project(old, project)
            self.assertEqual(json.loads(old.read_text()), project)
            self.assertEqual(old.with_name(old.name + ".v1-backup").read_text(), original)

    def test_v1_backup_falls_back_to_copy_without_hard_links(self):
        with tempfile.TemporaryDirectory() as directory:
            old = Path(directory) / "mix.fusion"
            source = {"version": 1, "clips": [{"start": 12.5}]}
            original = json.dumps(source)
            old.write_text(original)
            project = engine.migrate_project(source)
            with patch.object(
                engine.os,
                "link",
                side_effect=OSError(errno.EOPNOTSUPP, "Operation not supported"),
            ):
                engine.save_project(old, project)
            self.assertEqual(json.loads(old.read_text()), project)
            backup = old.with_name(old.name + ".v1-backup")
            self.assertEqual(backup.read_text(), original)
            self.assertEqual(
                sorted(path.name for path in old.parent.iterdir()),
                ["mix.fusion", "mix.fusion.v1-backup"],
            )

    def test_failed_v1_backup_copy_keeps_original_and_leaves_no_partial_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            old = Path(directory) / "mix.fusion"
            source = {"version": 1, "clips": [{"start": 12.5}]}
            original = json.dumps(source)
            old.write_text(original)
            project = engine.migrate_project(source)
            with patch.object(
                engine.os,
                "link",
                side_effect=OSError(errno.EOPNOTSUPP, "Operation not supported"),
            ), patch.object(engine.os, "replace", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    engine.save_project(old, project)
            self.assertEqual(old.read_text(), original)
            self.assertFalse(old.with_name(old.name + ".v1-backup").exists())
            self.assertEqual([path.name for path in old.parent.iterdir()], ["mix.fusion"])

    def test_downloader_never_shows_raw_credentials(self):
        title, action = failure_advice(ValueError("HTTP error 429 https://example.org/?token=sensitive"))
        self.assertEqual(title, "Rate limited")
        self.assertNotIn("sensitive", title + action)
        self.assertEqual(failure_advice(ValueError("Sign in to confirm you’re not a bot"))[0],
                         "Provider verification required")

    def test_local_prefab_provenance_and_duplicate_identity(self):
        import threading
        from prefabs import collect
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "hit.wav"
            with wave.open(str(source), "wb") as output:
                output.setparams((1, 2, 12000, 0, "NONE", ""))
                output.writeframes(bytes(12000))
            other = root / "duplicate.wav"
            shutil.copyfile(source, other)
            with patch.object(engine, "CACHE", root / "cache"):
                records = collect([source, other], "Example creator", "CC0",
                                  "https://example.org/asset", threading.Event())
            self.assertEqual(records[0]["hash"], records[1]["hash"])
            self.assertEqual(records[0]["creator"], "Example creator")
            self.assertEqual(records[1]["license"], "CC0")
            self.assertEqual(records[1]["filename"], "duplicate.wav")
