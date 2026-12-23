"""Offscreen regression tests for project relink and clipboard recovery."""

import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import numpy as np
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

import engine
import fusion
from fusion import Studio


class ProjectRecoveryUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.saved_cache = fusion.CACHE, engine.CACHE
        fusion.CACHE = engine.CACHE = self.root / "cache"
        self.window = Studio()
        self.window.resize(1280, 720)
        self.window.ask = lambda _: True
        self.warnings = []
        self.warning_patch = patch.object(
            fusion.QMessageBox,
            "warning",
            side_effect=lambda *args: self.warnings.append(args),
        )
        self.warning_patch.start()

    def tearDown(self):
        self.wait()
        self.warning_patch.stop()
        self.window.dirty = False
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        fusion.CACHE, engine.CACHE = self.saved_cache
        self.temp.cleanup()

    def wait(self):
        for _ in range(600):
            QTest.qWait(10)
            if not self.window.busy:
                QTest.qWait(20)
                return
        self.fail("background job did not finish")

    def write_wav(self, name, seconds, frequency=440):
        path = self.root / name
        rate = 44100
        ticks = np.arange(int(rate * seconds)) / rate
        samples = (0.25 * np.sin(2 * np.pi * frequency * ticks) * 32767).astype("<i2")
        with wave.open(str(path), "wb") as output:
            output.setparams((1, 2, rate, 0, "NONE", ""))
            output.writeframes(samples.tobytes())
        return path

    def test_relink_same_path_keeps_library_and_reloads(self):
        source = self.write_wav("song.wav", 2)
        self.window.add([str(source)])
        self.wait()
        project = self.root / "mix.fusion"
        self.window.path = str(project)
        self.window.save()
        source.unlink()
        self.window.load(str(project))
        self.wait()
        item = self.window.lib.topLevelItem(0)
        self.assertEqual(item.data(0, Qt.UserRole), str(source))
        self.assertEqual(item.text(7), "Unavailable")
        self.write_wav("song.wav", 2)
        self.warnings.clear()
        with patch.object(
            fusion.QFileDialog,
            "getOpenFileName",
            return_value=(str(source), ""),
        ):
            self.window.lib.setCurrentItem(item)
            self.window.relink()
        self.wait()
        self.assertEqual(self.warnings, [])
        self.assertEqual(self.window.d["files"], [str(source)])
        self.assertEqual([c["path"] for c in self.window.d["clips"]], [str(source)])
        self.assertIn(str(source), self.window.media)
        self.assertEqual(self.window.lib.topLevelItemCount(), 1)
        self.assertEqual(self.window.lib.topLevelItem(0).text(7), "Ready")
        self.window.save()
        self.window.load(str(project))
        self.wait()
        self.assertEqual(len(self.window.d["clips"]), 1)
        self.assertEqual(self.window.d["files"], [str(source)])

    def test_relink_sample_mode_accepts_shorter_source_repeat(self):
        source = self.write_wav("short.wav", 1)
        self.window.add([str(source)])
        self.wait()
        self.window.edit(
            lambda: self.window.d["clips"][0].update(sample=1.0, length=8.0)
        )
        project = self.root / "sample.fusion"
        self.window.path = str(project)
        self.window.save()
        source.unlink()
        self.window.load(str(project))
        self.wait()
        self.warnings.clear()
        replacement = self.write_wav("replacement.wav", 2)
        with patch.object(
            fusion.QFileDialog,
            "getOpenFileName",
            return_value=(str(replacement), ""),
        ):
            self.window.lib.setCurrentItem(self.window.lib.topLevelItem(0))
            self.window.relink()
        self.wait()
        self.assertEqual(self.warnings, [])
        self.assertEqual(self.window.d["files"], [str(replacement)])
        clip = self.window.d["clips"][0]
        self.assertEqual(clip["path"], str(replacement))
        self.assertEqual((clip["sample"], clip["length"]), (1.0, 8.0))
        self.assertIn(str(replacement), self.window.media)
        self.window.save()
        self.window.load(str(project))
        self.wait()
        self.assertEqual(self.window.d["clips"][0]["path"], str(replacement))

    def test_relink_too_short_warns_without_throwing(self):
        source = self.write_wav("long.wav", 4)
        self.window.add([str(source)])
        self.wait()
        project = self.root / "long.fusion"
        self.window.path = str(project)
        self.window.save()
        source.unlink()
        self.window.load(str(project))
        self.wait()
        self.warnings.clear()
        replacement = self.write_wav("too-short.wav", 1)
        with patch.object(
            fusion.QFileDialog,
            "getOpenFileName",
            return_value=(str(replacement), ""),
        ):
            self.window.lib.setCurrentItem(self.window.lib.topLevelItem(0))
            self.window.relink()
        self.wait()
        self.assertEqual(len(self.warnings), 1)
        self.assertEqual(self.warnings[0][1], "Replacement is too short")
        self.assertEqual(self.window.d["files"], [str(source)])
        self.assertEqual(self.window.d["clips"][0]["path"], str(source))
        self.assertNotIn(str(replacement), self.window.media)

    def test_copy_new_paste_does_not_create_ghost_clip(self):
        source = self.write_wav("clip.wav", 2)
        self.window.add([str(source)])
        self.wait()
        self.window.sel = {self.window.d["clips"][0]["id"]}
        self.window.copy()
        self.window.new()
        self.wait()
        self.assertEqual(self.window.d["clips"], [])
        self.assertEqual(self.window.copied, [])
        self.window.paste(0)
        self.assertEqual(self.window.d["clips"], [])
        self.assertEqual(self.window.d["files"], [])
        self.window.add([str(source)])
        self.wait()
        self.window.sel = {self.window.d["clips"][0]["id"]}
        self.window.copy()
        self.window.paste(10)
        self.assertEqual(len(self.window.d["clips"]), 2)
        self.assertEqual(self.window.d["files"], [str(source)])
        self.assertTrue(all(c["path"] == str(source) for c in self.window.d["clips"]))
        project = self.root / "paste.fusion"
        self.window.path = str(project)
        self.window.save()
        self.window.load(str(project))
        self.wait()
        self.assertEqual(len(self.window.d["clips"]), 2)
        self.assertEqual(self.window.d["files"], [str(source)])


if __name__ == "__main__":
    unittest.main()
