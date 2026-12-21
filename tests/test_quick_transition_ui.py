"""Regression test: Quick Transition must not silently discard a clip's
existing gain/tone automation. It must confirm before replacing a real
curve, and leave the clip completely untouched if the user declines.

This deliberately avoids constructing a full Studio()/QMainWindow: it
calls Studio.quickTransitionOut as an unbound function against a minimal
stand-in object that only implements .one()/.edit()/.msg, so no real
widget, window, or Qt event loop is involved. QMessageBox.question is
patched at the module level fusion.QMessageBox.question is looked up
from, so no real dialog can ever open, whatever the clip state."""
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from PyQt5.QtWidgets import QMessageBox

from engine import clip
import fusion


def _media(name="afterglow.wav"):
    return dict(path=name, duration=20.0, bpm=120, offset=0.0, key="C")


class _StudioStub:
    """Minimal stand-in exposing only what quickTransitionOut touches."""

    def __init__(self, c):
        self._clip = c
        self.msg = self  # .msg.setText(...) is a no-op sink here

    def setText(self, _text):
        pass

    def one(self):
        return self._clip

    def edit(self, fn):
        fn()


class QuickTransitionAutomationPreservation(unittest.TestCase):
    def setUp(self):
        self.clip = clip(_media(), 0)

    def _run(self):
        fusion.Studio.quickTransitionOut(_StudioStub(self.clip))

    def test_no_existing_automation_proceeds_without_asking(self):
        with patch.object(fusion.QMessageBox, "question") as asked:
            self._run()
        asked.assert_not_called()
        self.assertIn("Echo", self.clip["fx"])
        self.assertTrue(len(self.clip["gain_points"]) > 1)

    def test_flat_existing_points_do_not_require_confirmation(self):
        # A flat line (no variation) has nothing worth preserving.
        self.clip["gain_points"] = [(0.0, 1.0), (1.0, 1.0)]
        with patch.object(fusion.QMessageBox, "question") as asked:
            self._run()
        asked.assert_not_called()
        self.assertEqual(self.clip["gain_points"][0], (0.0, 1.0))
        self.assertEqual(self.clip["gain_points"][-1], (1.0, 0.0))

    def test_real_automation_prompts_and_is_replaced_on_yes(self):
        self.clip["gain_points"] = [(0.0, 1.0), (0.5, 0.3), (1.0, 0.8)]
        with patch.object(
            fusion.QMessageBox, "question", return_value=QMessageBox.Yes
        ) as asked:
            self._run()
        asked.assert_called_once()
        self.assertIn("Echo", self.clip["fx"])
        self.assertEqual(self.clip["gain_points"][0], (0.0, 1.0))
        self.assertEqual(self.clip["gain_points"][-1], (1.0, 0.0))

    def test_real_automation_leaves_clip_untouched_on_no(self):
        original_fx = list(self.clip["fx"])
        self.clip["gain_points"] = [(0.0, 1.0), (0.5, 0.3), (1.0, 0.8)]
        original_gain_points = list(self.clip["gain_points"])
        self.clip["tone_points"] = [(0.0, 0.0), (0.4, 0.9), (1.0, 0.1)]
        original_tone_points = list(self.clip["tone_points"])
        with patch.object(
            fusion.QMessageBox, "question", return_value=QMessageBox.No
        ) as asked:
            self._run()
        asked.assert_called_once()
        self.assertEqual(self.clip["fx"], original_fx)
        self.assertEqual(list(self.clip["gain_points"]), original_gain_points)
        self.assertEqual(list(self.clip["tone_points"]), original_tone_points)


if __name__ == "__main__":
    unittest.main()
