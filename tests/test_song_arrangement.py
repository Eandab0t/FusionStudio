import tempfile
import unittest
import wave
from pathlib import Path

from beatlab import RATE, new_pattern, render
from song_arrangement import (MAX_SONG_BARS, add_block, ensure_arrangement,
                              expand_arrangement)


class SongArrangement(unittest.TestCase):
    def pattern(self):
        pattern = new_pattern(120)
        pattern["hits"] = {"0:0": {"velocity": .7}}
        pattern["takes"] = {"B": {"hits": {"0:4": {"velocity": .5}}, "bars": 1}}
        ensure_arrangement(pattern)
        return pattern

    def test_reference_expansion_and_long_render_duration(self):
        pattern = self.pattern()
        add_block(pattern, "A", 0, 0)
        add_block(pattern, "B", 1, 16)
        self.assertEqual(pattern["song_arrangement"]["bars"], 17)
        expanded = expand_arrangement(pattern)
        self.assertEqual(expanded["bars"], 17)
        self.assertEqual(expanded["hits"]["0:0"]["velocity"], .7)
        self.assertEqual(expanded["hits"]["3:260"]["velocity"], .5)
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "song.wav"
            frames = render(expanded, target)
            expected = round(RATE * 17 * 4 * 60 / 120)
            self.assertEqual(frames, expected)
            with wave.open(str(target)) as audio:
                self.assertEqual(audio.getnframes(), expected)

    def test_live_take_edits_feed_linked_blocks(self):
        pattern = self.pattern()
        add_block(pattern, "A", 0, 0)
        first = expand_arrangement(pattern)
        pattern["hits"]["0:8"] = {"velocity": .25}
        changed = expand_arrangement(pattern)
        self.assertNotIn("0:8", first["hits"])
        self.assertEqual(changed["hits"]["0:8"]["velocity"], .25)

    def test_overlaps_missing_take_and_maximum_are_rejected(self):
        pattern = self.pattern()
        add_block(pattern, "A", 0, 0)
        before = len(pattern["song_arrangement"]["blocks"])
        with self.assertRaisesRegex(ValueError, "overlap"):
            add_block(pattern, "A", 0, 0)
        self.assertEqual(len(pattern["song_arrangement"]["blocks"]), before)
        pattern["take_ids"]["A"] = "replaced"
        with self.assertRaisesRegex(ValueError, "missing take"):
            expand_arrangement(pattern)

        pattern = self.pattern()
        add_block(pattern, "A", 0, MAX_SONG_BARS - 1)
        self.assertEqual(pattern["song_arrangement"]["bars"], MAX_SONG_BARS)
        with self.assertRaisesRegex(ValueError, "cannot exceed"):
            add_block(pattern, "A", 0, MAX_SONG_BARS)


if __name__ == "__main__":
    unittest.main()
