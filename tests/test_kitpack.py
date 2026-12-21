import json
import tempfile
import wave
import zipfile
from pathlib import Path
import unittest

from kitpack import export_kit, import_kit


class KitPack(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.wav = self.root / "break slice.wav"
        with wave.open(str(self.wav), "wb") as out:
            out.setparams((2, 2, 44100, 0, "NONE", ""))
            out.writeframes(b"\x00\x00\x00\x00" * 441)
        self.archive = self.root / "kit.fskit"

    def tearDown(self):
        self.tmp.cleanup()

    def test_export_import_deduplicates_and_keeps_patterns(self):
        lane = {"name": "Break chop", "category": "Loop", "path": str(self.wav),
                "start": 2.0, "duration": 0.5, "source_bpm": 140}
        pattern = {"name": "Jungle starter", "bank": "A", "bpm": 165, "bars": 1,
                   "events": [{"pad": 0, "step": 0, "velocity": 0.8}]}
        export_kit(self.archive, {"name": "Private kit", "creator": "Ean"},
                   {"A": {"name": "Amen Chops", "pads": {"0": lane, "1": lane}}}, [pattern])
        result = import_kit(self.archive, self.root / "kits")
        first = result["banks"]["A"]["pads"]["0"]["path"]
        second = result["banks"]["A"]["pads"]["1"]["path"]
        self.assertEqual(first, second)
        self.assertTrue(Path(first).is_file())
        self.assertEqual(result["patterns"][0]["events"], pattern["events"])
        self.assertEqual(result["kit"]["name"], "Private kit")

    def test_rejects_traversal_and_missing_sample(self):
        for sample_path, include_file in (("../outside.wav", True), ("samples/missing.wav", False)):
            with self.subTest(sample_path=sample_path):
                manifest = {"format": "fusion-studio-kit", "version": 1,
                            "kit": {"name": "Bad"},
                            "banks": {"A": {"pads": {"0": {"path": sample_path}}}},
                            "patterns": []}
                with zipfile.ZipFile(self.archive, "w") as out:
                    out.writestr("kit.json", json.dumps(manifest))
                    if include_file:
                        out.writestr("outside.wav", b"RIFF\0\0\0\0WAVE")
                with self.assertRaises(ValueError):
                    import_kit(self.archive, self.root / "kits")

    def test_long_song_arrangement_round_trips_through_kit(self):
        pattern = {"name": "Take A", "bank": "A", "slot": "A", "bpm": 165, "bars": 1,
                   "events": [{"pad": 0, "step": 0, "velocity": .8, "bank": "A"}]}
        arrangement = {"version": 1, "bars": 20, "tracks": ["Main", "Layer"],
                       "loop_start": 2, "loop_end": 19,
                       "blocks": [{"id": "b1", "slot": "A", "track": 0,
                                   "start_bar": 18, "length_bars": 1}]}
        export_kit(self.archive, {"name": "Long arrangement"},
                   {"A": {"pads": {"0": {"name": "Loop", "voice": "Kick"}}}},
                   [pattern], arrangement)
        result = import_kit(self.archive, self.root / "long-kit")
        self.assertEqual(result["arrangement"]["bars"], 20)
        self.assertEqual(result["arrangement"]["blocks"][0]["start_bar"], 18)
        self.assertEqual(result["patterns"][0]["slot"], "A")

    def test_rejects_arrangement_missing_take_and_same_track_overlap(self):
        pattern = {"name": "Take A", "bank": "A", "slot": "A", "bpm": 120, "bars": 1,
                   "events": [{"pad": 0, "step": 0}]}
        bank = {"A": {"pads": {"0": {"name": "Kick", "voice": "Kick"}}}}
        base = {"version": 1, "bars": 2, "tracks": ["Main"], "loop_start": 0,
                "loop_end": 2, "blocks": [
                    {"id": "one", "slot": "A", "track": 0, "start_bar": 0, "length_bars": 1},
                    {"id": "two", "slot": "A", "track": 0, "start_bar": 0, "length_bars": 1},
                ]}
        with self.assertRaisesRegex(ValueError, "overlap"):
            export_kit(self.archive, {"name": "Bad"}, bank, [pattern], base)
        base["blocks"] = [{"id": "missing", "slot": "B", "track": 0,
                           "start_bar": 0, "length_bars": 1}]
        with self.assertRaisesRegex(ValueError, "reference"):
            export_kit(self.archive, {"name": "Bad"}, bank, [pattern], base)


if __name__ == "__main__":
    unittest.main()
