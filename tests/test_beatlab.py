import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from beatlab import RATE, chop, new_pattern, render


class BeatLabAudio(unittest.TestCase):
    def test_render_exact_grid_and_non_destructive_output(self):
        with tempfile.TemporaryDirectory() as temp:
            source, target = (Path(temp) / name for name in ("hit.wav", "beat.wav"))
            with wave.open(str(source), "wb") as hit:
                hit.setparams((2, 2, RATE, 0, "NONE", ""))
                hit.writeframes(np.full((256, 2), 24000, dtype="<i2").tobytes())
            original = source.read_bytes()
            beat = new_pattern(120)
            beat["bars"] = 2
            beat["swing"] = .25
            beat["lanes"] = [dict(path=str(source), start=0, duration=.02)]
            beat["hits"] = {"0:1": {"velocity": .5}, "0:16": {}}
            self.assertEqual(render(beat, target), RATE * 4)
            with wave.open(str(target)) as wav:
                pcm = np.frombuffer(wav.readframes(wav.getnframes()), "<i2").reshape(-1, 2)
            swung = round(RATE * .125 * 1.25)
            self.assertFalse(pcm[:swung].any())
            self.assertGreater(pcm[swung:swung+256].max(), 11000)
            self.assertGreater(pcm[RATE*2:RATE*2+256].max(), 23000)
            self.assertFalse(pcm[swung+256:RATE*2].any())
            with self.assertRaises(FileExistsError):
                render(beat, target)
            self.assertEqual(source.read_bytes(), original)
            source.unlink()
            with self.assertRaisesRegex(ValueError, "Missing sample"):
                render(beat, target)

    def test_chop_snaps_toward_transients(self):
        peaks = [0] * 50
        peaks[22] = 1
        media = dict(duration=2, path="/test.wav", peaks=peaks)
        slices = chop(media, 2, True)
        self.assertAlmostEqual(slices[1]["start"], .88)
        self.assertEqual(chop(media, 2, False)[1]["start"], 1)

    def test_chord_and_meter_timing(self):
        with tempfile.TemporaryDirectory() as temp:
            beat = new_pattern(174)
            beat.update(bars=4, meter="3/4", lanes=[dict(voice="Piano")],
                        hits={"0:12": dict(notes=[69, 72, 76], steps=4, pan=1)})
            path = Path(temp) / "chord.wav"
            self.assertEqual(render(beat, path), round(RATE * 12 * 60 / 174))
            with wave.open(str(path)) as wav:
                pcm = np.frombuffer(wav.readframes(wav.getnframes()), "<i2").reshape(-1, 2)
            start = round(RATE * 3 * 60 / 174)
            self.assertFalse(pcm[:, 0].any())
            self.assertFalse(pcm[:start, 1].any())
            voice = pcm[start:start+12000, 1]
            spectrum = abs(np.fft.rfft(voice * np.hanning(len(voice))))
            for frequency in (440, 523.25, 659.25):
                index = round(frequency * len(voice) / RATE)
                self.assertGreater(max(spectrum[index-1:index+2]), spectrum.max() * .45)
            beat["bpm"] = 120
            self.assertEqual(render(beat, Path(temp) / "slower.wav"), RATE * 6)
            self.assertIn("0:12", beat["hits"])
