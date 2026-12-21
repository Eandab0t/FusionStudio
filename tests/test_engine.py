import os, tempfile, unittest, wave
from engine import *


class Audio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        for tempo in (100, 120):
            t = np.arange(44100 * 12) / 44100
            y = 0.06 * np.sin(2 * np.pi * 440 * t) + 0.6 * (
                (t - 0.15) % (60 / tempo) < 0.005
            )
            with wave.open(str(cls.root / f"{tempo}.wav"), "wb") as w:
                w.setparams((1, 2, 44100, 0, "NONE", ""))
                w.writeframes((y * 32767).astype("<i2").tobytes())
            sp.check_call(
                FF
                + ["-i", str(cls.root / f"{tempo}.wav"), str(cls.root / f"{tempo}.mp3")]
            )
        cls.media = [analyze(cls.root / f"{t}.mp3") for t in (100, 120)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def render(self, cs, **kw):
        return np.frombuffer(
            sp.check_output(graph(cs, **kw) + ["-ac", "2", "-f", "f32le", "-"]), "<f4"
        )[::2]

    def test_sync(self):
        a, b = [clip(m, i) for i, m in enumerate(self.media)]
        for c, t in zip([a, b], [100, 120]):
            print(t, c["bpm"], c["offset"])
            self.assertAlmostEqual(c["bpm"], t, delta=0.3)
            self.assertAlmostEqual(c["offset"], 0.15, delta=0.025)
        sync(a, 120, anchor(b))
        self.assertEqual(b["speed"], 1)
        y = self.render([a])
        self.assertAlmostEqual(len(y) / 44100, 10 + a["start"], delta=0.05)
        peak = np.argmax(abs(np.fft.rfft(y[44100 : 44100 * 5]))) / 4
        print("pitch Hz", peak)
        self.assertAlmostEqual(peak, 440, delta=2)
        for i in range(2, 16):
            j = round((0.15 + i * 0.5) * 44100)
            self.assertGreater(abs(y[j - 1800 : j + 1800]).max(), 0.17)

    def test_overlap(self):
        c = clip(self.media[1], 0, 0.3)
        y = self.render([c])
        self.assertFalse(y[:13000].any())
        z = self.render([c] * 16)
        self.assertLessEqual(abs(z).max(), 0.97)
        self.assertGreater(np.std(z), np.std(y) * 2)
        self.assertAlmostEqual(
            len(self.render([c], seek=1, stop=2)) / 44100, 1, places=2
        )

    def test_fx(self):
        c = clip(self.media[1], 0)
        y = self.render([c])
        for f in FX:
            c["fx"] = [f]
            z = self.render([c])
            self.assertEqual(len(y), len(z), f)
            self.assertGreater(abs(z - y).max(), 0.001, f)

    def test_split(self):
        c = clip(self.media[0], 0, 1)
        c["speed"] = 1.2
        b = split(c, 3)
        self.assertEqual(b["src"], 2.4)
        self.assertAlmostEqual(end(b), 11)

    def test_pitch(self):
        c = clip(self.media[1], 0)
        c["pitch"] = 12
        y = self.render([c])
        peak = np.argmax(abs(np.fft.rfft(y[44100 : 44100 * 4]))) / 3
        self.assertAlmostEqual(peak, 880, delta=5)
        self.assertAlmostEqual(len(y) / 44100, 12, delta=0.04)

    def test_correction(self):
        c = clip(self.media[0], 0)
        c["bpm"] *= 0.5
        sync(c, 100, 0)
        self.assertEqual(c["speed"], 2)
        c["bpm"] *= 2
        sync(c, 100, 0)
        self.assertEqual(c["speed"], 1)

    def test_invalid(self):
        p = self.root / "bad.mp3"
        p.write_bytes(b"broken")
        with self.assertRaises(Exception):
            analyze(p)

    def test_export(self):
        for ext in ("mp3", "wav", "flac"):
            p = self.root / ("mix." + ext)
            sp.check_call(
                graph([clip(x, i) for i, x in enumerate(self.media)]) + [str(p)]
            )
            self.assertAlmostEqual(analyze(p)["duration"], 12, delta=0.04)

    def test_production_edge_and_filter_automation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tone.wav"
            rate = 44100
            ticks = np.arange(rate) / rate
            signal = .24 * np.cos(2*np.pi*6000*ticks)
            with wave.open(str(path), "wb") as sound:
                sound.setparams((1, 2, rate, 0, "NONE", ""))
                sound.writeframes((signal*32767).astype("<i2").tobytes())
            media = analyze(path)
            item = clip(media, 0)
            item.update(declick=.005, tone_points=[[0, 0], [.48, 0], [.61, 1], [1, 1]])
            following = clip(media, 1, 1)
            command = graph([item, following], stop=2, offline=True)
            raw = sp.check_output(command + ["-f", "f32le", "-"])
            pcm = np.frombuffer(raw, "<f4").reshape(-1, 2)
            self.assertEqual(len(pcm), 2*rate)
            self.assertLess(abs(pcm[0, 0]), 1e-6)
            self.assertGreater(np.std(pcm[5000:15000, 0]), .1)
            self.assertLess(np.std(pcm[30000:41000, 0]), .02)
            self.assertGreater(np.std(pcm[45000:55000, 0]), .1)


if __name__ == "__main__":
    unittest.main()


def track(name, bpm=120, key="C"):
    return dict(path=name, title=name, duration=40, bpm=bpm, key=key, offset=0, confidence=0.9)


class QuickTransitionOut(unittest.TestCase):
    def test_adds_echo_and_sweeps_over_tail(self):
        fx, gain_points, tone_points = quick_transition_out(10.0, [])
        self.assertIn("Echo", fx)
        self.assertEqual(gain_points[0], (0.0, 1.0))
        self.assertEqual(gain_points[-1], (1.0, 0.0))
        self.assertEqual(tone_points[0], (0.0, 0.0))
        self.assertEqual(tone_points[-1], (1.0, 1.0))
        # 2s tail on a 10s clip starts the sweep at fraction 0.8
        self.assertAlmostEqual(gain_points[1][0], 0.8)

    def test_does_not_duplicate_existing_echo(self):
        fx, _, _ = quick_transition_out(10.0, ["Echo", "Reverse"])
        self.assertEqual(fx.count("Echo"), 1)
        self.assertIn("Reverse", fx)

    def test_tail_clamped_to_half_of_short_clip(self):
        # A 1s clip can't fit a 2s tail; sweep must still start mid-clip.
        fx, gain_points, _ = quick_transition_out(1.0, [])
        self.assertAlmostEqual(gain_points[1][0], 0.5)

    def test_rejects_zero_length_clip(self):
        with self.assertRaises(ValueError):
            quick_transition_out(0, [])


class LoudnessGainOffset(unittest.TestCase):
    def test_quiet_track_gets_positive_gain(self):
        self.assertAlmostEqual(loudness_gain_offset(-20.0), 6.0)

    def test_loud_track_gets_negative_gain(self):
        self.assertAlmostEqual(loudness_gain_offset(-8.0), -6.0)

    def test_on_target_track_gets_no_change(self):
        self.assertAlmostEqual(loudness_gain_offset(-14.0), 0.0)

    def test_extreme_measurement_is_clamped(self):
        self.assertAlmostEqual(loudness_gain_offset(-40.0), 12.0)
        self.assertAlmostEqual(loudness_gain_offset(10.0), -12.0)


class MeasureLoudnessArgs(unittest.TestCase):
    def test_builds_offline_single_clip_ebur128_graph(self):
        m = track("afterglow", 124, "C")
        args = measure_loudness_args(m)
        self.assertIn("ffmpeg", args)
        joined = " ".join(args)
        self.assertIn("ebur128", joined)
        self.assertIn(m["path"], joined)


class LevelMatchGain(unittest.TestCase):
    def test_adds_correction_to_nonzero_existing_gain(self):
        # Existing manual +3dB must be respected, not discarded: a quiet
        # (-20 LUFS) source wants +6dB of correction, landing at +9dB.
        result = level_match_gain(current_gain=3.0, measured_lufs=-20.0, measured_peak=-18.0)
        self.assertAlmostEqual(result["gain"], 9.0)
        self.assertFalse(result["peak_limited"])

    def test_on_target_quiet_peak_is_a_no_op_beyond_existing_gain(self):
        result = level_match_gain(current_gain=2.0, measured_lufs=-14.0, measured_peak=-20.0)
        self.assertAlmostEqual(result["gain"], 2.0)
        self.assertAlmostEqual(result["predicted_lufs"], -14.0)
        self.assertFalse(result["peak_limited"])

    def test_correction_is_clamped_to_max_correction(self):
        result = level_match_gain(current_gain=0.0, measured_lufs=-40.0, measured_peak=-30.0,
                                   max_correction=12.0)
        self.assertAlmostEqual(result["gain"], 12.0)
        result = level_match_gain(current_gain=0.0, measured_lufs=10.0, measured_peak=-5.0,
                                   max_correction=12.0)
        self.assertAlmostEqual(result["gain"], -12.0)

    def test_quiet_but_peaky_material_is_capped_by_true_peak_not_overstated(self):
        # -24 LUFS wants +10dB of correction, but the source already peaks
        # at -3 dBTP, so +10dB would predict +7 dBTP -- well past clipping.
        # The -1 dBTP ceiling must win, and the result must say so honestly
        # rather than claim the -14 LUFS target was reached.
        result = level_match_gain(current_gain=0.0, measured_lufs=-24.0, measured_peak=-3.0)
        self.assertTrue(result["peak_limited"])
        self.assertAlmostEqual(result["predicted_peak"], -1.0)
        self.assertLess(result["predicted_lufs"], -14.0)
        self.assertAlmostEqual(result["gain"], 2.0)  # just enough to reach -1 dBTP from -3

    def test_result_is_clamped_to_ui_supported_gain_range(self):
        # A clip already sitting at the UI's gain floor, asked for a large
        # additional negative correction, must not go further out of range.
        result = level_match_gain(current_gain=-58.0, measured_lufs=10.0, measured_peak=5.0,
                                   gain_range=(-60.0, 18.0))
        self.assertGreaterEqual(result["gain"], -60.0)
        self.assertLessEqual(result["gain"], 18.0)


class HasClipAutomation(unittest.TestCase):
    def test_empty_or_missing_points_is_not_automation(self):
        self.assertFalse(has_clip_automation(None))
        self.assertFalse(has_clip_automation([]))

    def test_single_point_is_not_automation(self):
        self.assertFalse(has_clip_automation([(0.0, 1.0)]))

    def test_flat_line_is_not_automation(self):
        self.assertFalse(has_clip_automation([(0.0, 1.0), (1.0, 1.0)]))

    def test_varying_curve_is_automation(self):
        self.assertTrue(has_clip_automation([(0.0, 1.0), (0.5, 0.4), (1.0, 0.0)]))
