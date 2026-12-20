import unittest, tempfile, threading
from pathlib import Path
from unittest.mock import patch
import engine
from engine import *
from transport import windows


class Mix(unittest.TestCase):
    def test_preview_quality_isolated_from_export(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "preview-tone.wav"
            sp.check_call(FF + ["-f", "lavfi", "-i", "sine=frequency=440:duration=6", str(p)])
            m = analyze(p)
            c = clip(m, 0)
            c.update(speed=1.15, sync=False)

            balanced = graph([c])
            self.assertEqual(balanced, graph([c], preview_quality="Balanced"))
            low = graph([c], preview_quality="Low")
            high = graph([c], preview_quality="High")
            self.assertIn("sample_rates=22050", low[low.index("-filter_complex") + 1])
            self.assertIn("-ar", low)
            self.assertEqual(low[low.index("-ar") + 1], "44100")
            self.assertIn("pitchq=quality", high[high.index("-filter_complex") + 1])
            self.assertIn("channels=together", high[high.index("-filter_complex") + 1])
            self.assertEqual(
                graph([c], offline=True),
                graph([c], offline=True, preview_quality="Low"),
            )
            with self.assertRaises(ValueError):
                graph([c], preview_quality="Ultra")

            for quality in ("Low", "Balanced", "High"):
                pcm = sp.check_output(
                    graph([c], preview_quality=quality) + ["-ac", "2", "-f", "f32le", "-"]
                )
                self.assertAlmostEqual(len(pcm) / 8 / 44100, 6 / 1.15, delta=0.05)

    def test_crossfade(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "tone.wav"
            sp.check_call(FF + ["-f", "lavfi", "-i", "sine=440:d=6", str(p)])
            m = analyze(p)
            self.assertEqual(m["key"], "?")
            a, b = clip(m, 0), clip(m, 1)
            for c in (a, b):
                c.update(bpm=120, offset=0.1)
            self.assertAlmostEqual(transition(a, b, 4), 2)

            def samples(c):
                return np.frombuffer(
                    sp.check_output(graph([c]) + ["-f", "f32le", "-"]), "<f4"
                )[::2]

            x = samples(a)
            y = samples(b)
            power = x[-88200:] ** 2 + y[-6 * 44100 : -4 * 44100] ** 2
            rms = power.reshape(20, -1).mean(axis=1)
            self.assertLess(np.ptp(rms) / rms.mean(), 0.01)
            self.assertAlmostEqual(end(b), 10)
            b.update(bpm=100, offset=0.2)
            transition(a, b, 3)
            self.assertAlmostEqual(b["speed"], 1.2)
            self.assertEqual(a["speed"], 1)
            self.assertAlmostEqual(
                (anchor(b) - anchor(a)) / 0.5, round((anchor(b) - anchor(a)) / 0.5)
            )
            with self.assertRaises(ValueError):
                transition(a, b, 50)

    def test_camelot(self):
        self.assertEqual(
            [camelot(k) for k in ("C", "Am", "G", "Em", "?")],
            ["8B", "8A", "9B", "9A", "?"],
        )
        self.assertEqual(len(set(map(camelot, NOTES))), 24)

    def test_window(self):
        cs = [dict(start=i * 24, length=24, speed=1) for i in range(150)]
        parts = list(windows(cs, 0, None))
        self.assertLessEqual(max(len(g) for g, _, _ in parts), 8)
        self.assertEqual(sum(len(g) for g, _, _ in parts), 150)
        self.assertEqual(len(next(windows(cs, 3580, None))[0]), 1)

    def test_cleanup(self):
        with tempfile.TemporaryDirectory() as d, patch.object(engine, "CACHE", Path(d)):
            p = Path(d)
            for name in ("a" * 64, "b" * 64, "recovery", "custom"):
                (p / (name + ".json")).write_text("123")
            engine.prune_cache(3)
            self.assertEqual(len(list(p.glob("*.json"))), 3)
            self.assertTrue((p / "recovery.json").exists())
