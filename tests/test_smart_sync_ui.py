import copy
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtWidgets import QApplication, QWidget

from ui_alignment import Alignment
from ui_smart_sync import SmartSync


APP = QApplication.instance() or QApplication([])


def pulses(tempo=120):
    import numpy as np
    points = np.zeros(600)
    beats = np.arange(.12, 24, 60 / tempo)
    points[np.rint(beats * 25).astype(int)] = .9
    return dict(peaks=points.tolist(), duration=24, key="C", key_confidence=.8,
                bpm=tempo, confidence=.9)


class FakeStudio(QWidget):
    def __init__(self):
        super().__init__()
        self.session = 1
        self.busy = False
        self.sel = {"incoming"}
        self.back = "reference"
        self.undo = []
        self.d = {"back": "reference", "clips": [
            dict(id="reference", path="reference.wav", lane=0, start=0, src=0,
                 length=24, offset=.12, bpm=120, key="C", speed=1, pitch=0,
                 lock=True, sync=False, fx=[]),
            dict(id="incoming", path="incoming.wav", lane=1, start=.18, src=0,
                 length=24, offset=.12, bpm=120, key="C", speed=1, pitch=0,
                 lock=True, sync=False, fx=[]),
        ]}
        self.media = {"reference.wav": pulses(), "incoming.wav": pulses()}

    def job(self, work, complete):
        complete(work())

    def edit(self, action):
        before = copy.deepcopy(self.d)
        action()
        if self.d != before:
            self.undo.append(before)

    def back_once(self):
        self.d = self.undo.pop()


class SmartSyncDialog(unittest.TestCase):
    def test_alignment_edits_persists_and_resets_manual_beat_map(self):
        studio = FakeStudio()
        dialog = Alignment(studio, studio.d["clips"][0], studio.d["clips"][1])
        original_map = list(dialog.draft["beat_map"])
        dialog.add_map_anchor()
        self.assertEqual(len(dialog.draft["beat_map"]), len(original_map) + 1)
        row = dialog.map_table.currentRow()
        self.assertGreaterEqual(row, 0)
        dialog.mark_downbeat()
        self.assertAlmostEqual(dialog.draft["beat_map"][row]["beat"], 0)
        self.assertAlmostEqual(
            dialog.draft["offset"], dialog.draft["beat_map"][row]["source_time"]
        )
        dialog.commit()
        self.assertIn("beat_map", studio.d["clips"][1])
        self.assertEqual(studio.d["clips"][0].get("beat_map"), None)

        reopened = Alignment(studio, studio.d["clips"][0], studio.d["clips"][1])
        self.assertEqual(reopened.draft["beat_map"], studio.d["clips"][1]["beat_map"])
        reopened.reset()
        self.assertEqual(reopened.draft["beat_map"], studio.d["clips"][1]["beat_map"])
        studio.back_once()
        self.assertNotIn("beat_map", studio.d["clips"][1])

    def test_selected_song_sync_review_apply_keeps_reference_unchanged(self):
        studio = FakeStudio()
        before_reference = dict(studio.d["clips"][0])
        dialog = SmartSync(studio)
        dialog.scope.setCurrentIndex(1)
        dialog.beat_sync.setChecked(True)
        dialog.pitch_sync.setChecked(True)
        dialog.analyze()
        self.assertEqual(dialog.table.rowCount(), 1)
        self.assertIsNotNone(dialog.proposals[0][1])
        self.assertIn("120.0→120.0 BPM", dialog.table.item(0, 1).text())
        self.assertIn("C→C", dialog.table.item(0, 1).text())
        self.assertIsNotNone(dialog.table.cellWidget(0, 3))
        item, proposal, _ = dialog.proposals[0]
        compare = Alignment(studio, studio.d["clips"][0], item, proposal)
        self.assertEqual(compare.comparison()[1]["speed"], proposal["speed"])
        compare.before.setChecked(True)
        self.assertEqual(compare.comparison()[1], item)
        dialog.table.item(0, 0).setCheckState(2)
        dialog.apply()
        self.assertEqual(studio.d["clips"][0], before_reference)
        self.assertEqual(studio.d["clips"][1]["pitch"], 0)


if __name__ == "__main__":
    unittest.main()
