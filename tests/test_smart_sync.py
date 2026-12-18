import unittest

import numpy as np

from engine import anchor
from ui_smart_sync import local_tempos, make_proposal


def pulses(*tempos):
    points = np.zeros(300 * len(tempos))
    for section, tempo in enumerate(tempos):
        beats = np.arange(.12, 12, 60 / tempo)
        points[section*300 + np.rint(beats * 25).astype(int)] = .9
    return dict(peaks=points.tolist(), duration=len(tempos)*12)


class SmartSync(unittest.TestCase):
    def setUp(self):
        self.ref = dict(start=0, src=0, offset=.12, bpm=120, speed=1, fx=[], length=24)
        self.clip = dict(self.ref, start=.18)

    def test_steady_proposal_and_half_time(self):
        incoming = dict(self.clip, bpm=60)
        proposal, note = make_proposal(incoming, pulses(120, 120), self.ref)
        self.assertIsNotNone(proposal, note)
        self.assertEqual(proposal["bpm"], 120)
        self.assertEqual(proposal["speed"], 1)
        self.assertAlmostEqual(anchor(proposal), anchor(self.ref))
        self.assertEqual(incoming["start"], .18)

    def test_detected_drift_is_review_only(self):
        media = pulses(120, 135)
        self.assertEqual(len(local_tempos(media)), 2)
        proposal, note = make_proposal(self.clip, media, self.ref)
        self.assertIsNone(proposal)
        self.assertIn("tempo drift", note)

    def test_silence_never_proposes_edit(self):
        proposal, _ = make_proposal(self.clip, dict(peaks=[0]*300, duration=12), self.ref)
        self.assertIsNone(proposal)
