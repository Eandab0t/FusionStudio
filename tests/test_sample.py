import tempfile
import unittest
from pathlib import Path
import numpy as np
from engine import FF, clip, graph, sp, split


class Samples(unittest.TestCase):
    def test_repeat_seek_and_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "pattern.wav")
            sp.check_call(
                FF + ["-f", "lavfi", "-i", "aevalsrc=0.1*sin(2*PI*120*t)*t:d=1", path]
            )
            c = clip(dict(path=path, duration=1, bpm=120, key="?", offset=0), 0)
            c.update(sample=1, length=5)

            def render(item, **opts):
                return np.frombuffer(
                    sp.check_output(graph([item], **opts) + ["-f", "f32le", "-"]), "<f4"
                )[::2]

            whole = render(c)
            self.assertEqual(len(whole), 5 * 44100)
            np.testing.assert_array_equal(whole[:44100], whole[-44100:])
            np.testing.assert_array_equal(
                render(c, seek=3.5), whole[int(3.5 * 44100) :]
            )
            tail = split(c, 2.5)
            np.testing.assert_array_equal(
                render(tail, seek=2.5), whole[int(2.5 * 44100) :]
            )
            c.update(gain_points=[[0, 0], [0.5, 1], [1, 0]])
            shaped = render(c)
            self.assertLess(np.std(shaped[:4000]), np.std(shaped[40000:50000]) / 5)
            self.assertEqual(len(shaped), int(2.5 * 44100))
            tail = split(c, 1.25)
            self.assertEqual(c["gain_points"][-1], [1, 1])
            self.assertEqual(tail["gain_points"][0], [0, 1])
            c.update(sample=1, speed=0.7, fx=["Reverse"])
            self.assertGreater(len(render(c)), 44100)

    def test_hold_gain_matches_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "tone.wav")
            sp.check_call(FF + ["-f", "lavfi", "-i", "sine=440:d=4", path])
            c = clip(dict(path=path, duration=4, bpm=120, key="?", offset=0), 0)
            c.update(gain_mode="Hold", gain_points=[[0, 0], [0.5, 1]])

            def render(clips):
                return np.frombuffer(
                    sp.check_output(graph(clips) + ["-f", "f32le", "-"]), "<f4"
                )[::2]

            whole = render([c])
            self.assertEqual(np.max(abs(whole[:87000])), 0)
            self.assertGreater(np.max(abs(whole[90000:])), 0.05)
            tail = split(c, 1)
            self.assertEqual(tail["gain_mode"], "Hold")
            split_output = render([c, tail])
            np.testing.assert_allclose(whole[90000:], split_output[90000:], atol=1e-6)
