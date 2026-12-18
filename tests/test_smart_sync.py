import unittest

import numpy as np

from engine import anchor
from ui_smart_sync import local_tempos, make_proposal, transpose_key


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

    def test_pitch_only_matches_key_without_requiring_a_beat_grid(self):
        incoming = dict(self.clip, bpm=0, key="C", pitch=0, lock=True)
        reference = dict(self.ref, bpm=0, key="D", pitch=0, lock=True)
        proposal, note = make_proposal(
            incoming, {}, reference, beat=False, pitch=True, pitch_mode="Exact key"
        )
        self.assertEqual(proposal["pitch"], 2)
        self.assertEqual(proposal["lock"], True)
        self.assertIn("C→D", note)
        self.assertEqual(incoming["pitch"], 0)

    def test_combined_sync_preserves_pitch_while_locking_tempo(self):
        incoming = dict(self.clip, bpm=120, key="C", pitch=0, speed=1.05, lock=False)
        reference = dict(self.ref, key="C", pitch=0, speed=1, lock=True)
        proposal, note = make_proposal(
            incoming, pulses(120, 120), reference,
            beat=True, pitch=True, pitch_mode="Exact key", alignment=16,
        )
        self.assertIsNotNone(proposal, note)
        self.assertTrue(proposal["lock"])
        # Combined sync removes the speed-derived pitch so the result matches reference key C.
        self.assertAlmostEqual(proposal["pitch"], 0)
        self.assertEqual(proposal["speed"], 1)
        self.assertIn("pulse", note)

    def test_major_minor_difference_is_flagged_for_exact_match(self):
        incoming = dict(self.clip, key="Am", pitch=0)
        reference = dict(self.ref, key="C", pitch=0)
        proposal, note = make_proposal(
            incoming, {}, reference, beat=False, pitch=True, pitch_mode="Exact key"
        )
        self.assertIsNone(proposal)
        self.assertIn("Major/minor differ", note)

    def test_pitch_adjustment_is_bounded_and_key_transposition_keeps_mode(self):
        self.assertEqual(transpose_key("Am", 2), "Bm")
        incoming = dict(self.clip, key="C", pitch=0)
        reference = dict(self.ref, key="F#", pitch=0)
        proposal, note = make_proposal(
            incoming, {}, reference, beat=False, pitch=True, pitch_mode="Exact key"
        )
        self.assertIsNone(proposal)
        self.assertIn("review the large shift", note)
