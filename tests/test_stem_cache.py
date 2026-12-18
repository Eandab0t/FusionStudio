import os
import tempfile
import time
import unittest
import wave
from pathlib import Path
from threading import Event
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import jobs
from PyQt5.QtWidgets import QApplication
from PyQt5.QtTest import QTest
from stem_dialog import StemSeparationDialog


class StemCacheIndicators(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "original.wav"
        with wave.open(str(self.source), "wb") as audio:
            audio.setparams((2, 2, 44100, 441, "NONE", "not compressed"))
            audio.writeframes(b"\0\0\0\0" * 441)
        self.home = self.root / "home"
        self.model = self.home / ".local/share/fusion-studio/models"
        self.model.mkdir(parents=True)
        (self.model / "htdemucs.yaml").write_text("test model configuration")
        self.cache = self.root / "cache"
        self.cache.mkdir()
        self.patches = [
            patch.object(jobs, "CACHE", self.cache),
            patch.object(Path, "home", return_value=self.home),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def write_stem(self, directory, name):
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{name}.wav"
        with wave.open(str(path), "wb") as audio:
            audio.setparams((2, 2, 44100, 441, "NONE", "not compressed"))
            audio.writeframes(b"\0\0\0\0" * 441)
        return path

    def cached_directory(self, source, quality):
        model_hash = jobs.fingerprint(self.model / "htdemucs.yaml")[:16]
        return self.cache / "stems" / jobs.fingerprint(source) / f"htdemucs-v1-{model_hash}" / quality

    def wait_for_scan(self, dialog):
        deadline = time.monotonic() + 3
        while dialog.pending and time.monotonic() < deadline:
            self.app.processEvents()
            QTest.qWait(10)
        self.assertFalse(dialog.pending, "background stem-cache scan timed out")

    def test_cached_quality_is_indicated_reused_and_tracks_output_type(self):
        fast = self.cached_directory(self.source, "Fast")
        vocal = self.write_stem(fast, "vocals")
        dialog = StemSeparationDialog(str(self.source))
        try:
            self.wait_for_scan(dialog)
            self.assertEqual(dialog.cache["Fast"], "cached")
            self.assertEqual(dialog.indicators["Fast"].text(), "✓ Cached")
            dialog.quality.setCurrentText("Fast")
            self.assertEqual(dialog.action.text(), "Reuse cached stems")

            output = jobs.separate(str(self.source), "Vocals", "Fast", Event(), lambda _: None)
            self.assertEqual(output, [str(vocal)])

            moved = self.root / "renamed-source.wav"
            self.source.rename(moved)
            self.assertEqual(jobs.stem_cache_status(str(moved), "Vocals")["Fast"], "cached")
            dialog.path = str(moved)
            dialog.output.setCurrentText("Four stems")
            self.wait_for_scan(dialog)
            self.assertEqual(dialog.cache["Fast"], "partial")
            self.assertEqual(dialog.indicators["Fast"].text(), "◐ Partially cached")
            self.assertEqual(dialog.action.text(), "Complete using cached stems")

            dialog.regenerate.setChecked(True)
            self.assertEqual(dialog.action.text(), "Regenerate stems")
        finally:
            dialog.close()

    def test_corrupt_stem_is_not_reported_as_cached(self):
        fast = self.cached_directory(self.source, "Fast")
        fast.mkdir(parents=True)
        (fast / "vocals.wav").write_bytes(b"not actually a wav" * 10)
        self.assertEqual(jobs.stem_cache_status(str(self.source), "Vocals")["Fast"], "none")


if __name__ == "__main__":
    unittest.main()
