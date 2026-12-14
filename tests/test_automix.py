import math
import tempfile
import threading
import unittest
from pathlib import Path

from engine import FF, anchor, automix, clip, end, graph, sp
from jobs import mix_health


def track(name, bpm, key, offset=0):
    return dict(
        path=name,
        title=name,
        duration=40,
        bpm=bpm,
        key=key,
        offset=offset,
        confidence=0.9,
    )


class Automix(unittest.TestCase):
    def test_order_is_editable_and_grid_matches(self):
        tracks = [
            track("opening", 120, "C"),
            track("distant", 119, "F#", 0.17),
            track("compatible", 122, "G", 0.11),
        ]
        clips, reasons = automix(tracks, 120, 8, start=300, lanes=(4, 5))
        self.assertEqual(
            [c["path"] for c in clips], ["opening", "compatible", "distant"]
        )
        self.assertEqual([c["lane"] for c in clips], [4, 5, 4])
        self.assertEqual(clips[0]["start"], 300)
        self.assertIn("Compatible", reasons[1])
        for a, b in zip(clips, clips[1:]):
            self.assertAlmostEqual(a["mix_out"], b["mix_in"])
            self.assertAlmostEqual(end(a) - b["start"], a["mix_out"])
            grid = (anchor(b) - anchor(a)) * 2
            self.assertAlmostEqual(grid, round(grid))
        self.assertGreater(clips[2]["start"], end(clips[0]))
        self.assertEqual(tracks[2]["bpm"], 122)
        self.assertEqual(
            [c["path"] for c in automix(tracks, 120, 8, False)[0]],
            [m["path"] for m in tracks],
        )

    def test_weak_and_excessive_stretch(self):
        a, b = track("a", 120, "C"), track("b", 120, "?")
        b["confidence"] = 0.2
        with self.assertRaisesRegex(ValueError, "Weak beat"):
            automix([a, b], 120, 8)
        b.update(confidence=0.9, bpm=80)
        with self.assertRaisesRegex(ValueError, "closer tempo"):
            automix([a, b], 120, 8)
        b.update(bpm=120, duration=3)
        with self.assertRaisesRegex(ValueError, "too short"):
            automix([a, b], 120, 8)

    def test_meter_matches_rendered_gain(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "tone.wav")
            sp.check_call(FF + ["-f", "lavfi", "-i", "sine=440:d=3", path])
            c = clip(dict(track(path, 120, "?"), duration=3), 0)

            def measure(gain):
                return mix_health(
                    graph([c], gain, stop=3, measure=True),
                    3,
                    threading.Event(),
                    lambda _: None,
                )

            a, b = measure(0), measure(-6)
            self.assertTrue(all(math.isfinite(value) for value in (*a, *b)))
            self.assertAlmostEqual(a[0] - b[0], 6, places=1)
            self.assertAlmostEqual(a[1] - b[1], 6, places=1)

    def test_partial_pcm_reads_are_reassembled(self):
        from io import BytesIO
        from types import SimpleNamespace
        from transport import Playback

        sent = []
        data = [b"\x01\x00\x02", b"\x00\x03", b"\x00\x04\x00", b""]
        output = SimpleNamespace(
            queued=lambda: sum(map(len, sent)), write=sent.append, pause=lambda _: None
        )
        player = Playback.__new__(Playback)
        player.out = output
        player.start = player.sent = player.underruns = player.peak = 0
        player.running = player.repeating = player.eof = False
        player.loop = None
        player.partial = b""
        player.parts = iter(())
        player.log = BytesIO()
        player.source = SimpleNamespace(
            stdout=SimpleNamespace(read=lambda _: data.pop(0), close=lambda: None),
            poll=lambda: 0,
            returncode=0,
        )
        self.assertTrue(player.pump())
        self.assertTrue(player.eof)
        self.assertEqual(sent, [b"\x01\x00\x02\x00", b"\x03\x00\x04\x00"])
