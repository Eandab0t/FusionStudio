import struct
import unittest

from jobs import _valid_stem


def wav_bytes(channels=2, rate=44100, bits=16, frames=10, fmt_code=1):
    align = channels * ((bits + 7) // 8)
    data = b"\0" * (frames * align)
    fmt_chunk = struct.pack("<HHIIHH", fmt_code, channels, rate, rate * align, align, bits)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt_chunk)) + fmt_chunk
    body += b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


class ValidStem(unittest.TestCase):
    def check(self, data, tmp_path_factory=None):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "stem.wav"
            path.write_bytes(data)
            return _valid_stem(path)

    def test_ordinary_wav_is_valid(self):
        self.assertTrue(self.check(wav_bytes()))

    def test_missing_file_is_invalid(self):
        from pathlib import Path

        self.assertFalse(_valid_stem(Path("/nonexistent/stem.wav")))

    def test_too_small_is_invalid(self):
        self.assertFalse(self.check(b"RIFF\0\0\0\0WAVE"))

    def test_wrong_riff_tag_is_invalid(self):
        bad = bytearray(wav_bytes())
        bad[0:4] = b"JUNK"
        self.assertFalse(self.check(bytes(bad)))

    def test_no_data_chunk_is_invalid(self):
        fmt_chunk = struct.pack("<HHIIHH", 1, 2, 44100, 44100 * 4, 4, 16)
        body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt_chunk)) + fmt_chunk
        data = b"RIFF" + struct.pack("<I", len(body)) + body
        self.assertFalse(self.check(data))

    def test_odd_channel_count_is_invalid(self):
        self.assertFalse(self.check(wav_bytes(channels=3)))

    def test_empty_data_chunk_is_invalid(self):
        self.assertFalse(self.check(wav_bytes(frames=0)))

    def test_chunk_length_past_end_of_file_is_invalid(self):
        bad = bytearray(wav_bytes())
        # Claim the data chunk is far larger than the file actually holds.
        data_at = bad.rfind(b"data") + 4
        bad[data_at:data_at + 4] = struct.pack("<I", 10_000_000)
        self.assertFalse(self.check(bytes(bad)))


if __name__ == "__main__":
    unittest.main()
