import json
import math
import tempfile
import unittest
from pathlib import Path

import engine


class BeatMap(unittest.TestCase):
    def test_legacy_grid_matches_bpm_and_offset(self):
        points = engine.legacy_beat_map(120, 120, 0.25, 0.8)
        self.assertAlmostEqual(engine.beat_at(points, 0), -0.5)
        self.assertAlmostEqual(engine.beat_at(points, 60), 119.5)
        self.assertAlmostEqual(engine.source_at_beat(points, 0), 0.25)
        self.assertEqual(points[0]["confidence"], 0.8)

    def test_piecewise_map_and_inverse(self):
        points = engine.validate_beat_map([
            {"source_time": 0, "beat": 0, "confidence": .9},
            {"source_time": 4, "beat": 8, "confidence": .7},
            {"source_time": 10, "beat": 16, "confidence": .4},
        ], 10)
        for beat in (-2, 0, 3, 8, 12, 16, 20):
            self.assertAlmostEqual(engine.beat_at(points, engine.source_at_beat(points, beat)), beat)
        self.assertAlmostEqual(engine.beat_at(points, 7), 12)

    def test_invalid_maps_are_rejected(self):
        valid = [
            {"source_time": 0, "beat": 0},
            {"source_time": 5, "beat": 10},
        ]
        malformed = [
            valid[:1],
            [valid[0], {"source_time": 0, "beat": 1}],
            [valid[0], {"source_time": 5, "beat": 0}],
            [valid[0], {"source_time": math.nan, "beat": 10}],
            [valid[0], {"source_time": 5, "beat": 10, "confidence": 1.1}],
        ]
        for points in malformed:
            with self.subTest(points=points), self.assertRaises(ValueError):
                engine.validate_beat_map(points, 5)
        with self.assertRaises(ValueError):
            engine.validate_beat_map(valid, 4)

    def test_clip_creation_and_old_project_compatibility(self):
        media = dict(path="fixture.wav", duration=20, bpm=100, offset=.2,
                     key="C", confidence=.8)
        item = engine.clip(media, 0)
        self.assertAlmostEqual(engine.beat_at(item["beat_map"], 10), (10-.2)*100/60)
        no_analysis = engine.clip({**media, "duration": 0, "bpm": 0}, 0)
        self.assertNotIn("beat_map", no_analysis)
        old = {"version": 2, "clips": [{"bpm": 100, "offset": .2}]}
        self.assertEqual(engine.migrate_project(old), old)
        new = {"version": 2, "clips": [{**old["clips"][0], "beat_map": item["beat_map"]}]}
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder) / "roundtrip.fusion"
            engine.save_project(project, new)
            restored = engine.migrate_project(json.loads(project.read_text()))
        self.assertEqual(restored["clips"][0]["beat_map"], item["beat_map"])


if __name__ == "__main__":
    unittest.main()
