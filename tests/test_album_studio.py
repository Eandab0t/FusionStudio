import hashlib
import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from album_tools import (album_track, embedded_art_matches, empty_album, export_album_files,
                        load_album, read_tags, save_album, scan_project_media, validate_album,
                        validate_artwork, write_tags)


class AlbumStudioTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.wav = self.root / "source.wav"
        subprocess.check_call(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                               "sine=frequency=440:duration=1.1", "-ac", "2", str(self.wav)])
        self.cover = self.root / "cover.png"
        # Minimal valid PNG container; Qt is not needed in the model tests.
        import struct, zlib
        raw = b"\x00" + b"\x20\x60\xc0\xff" * 2
        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
        self.cover.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", 2, 1, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

    def tearDown(self):
        self.temp.cleanup()

    def make_album(self):
        track = album_track(self.wav)
        track.update(title="Opening", artist="Singer", track="1/1")
        album = empty_album()
        album.update(title="Test Release", artist="Album Artist", year="2026",
                     genre="Electronic", artwork=str(self.cover), tracks=[track])
        return album

    def test_project_saves_and_reopens_with_portable_artwork(self):
        project = self.root / "release.falbum"
        saved = save_album(project, self.make_album())
        restored = load_album(saved)
        self.assertEqual(restored["tracks"][0]["title"], "Opening")
        self.assertEqual(Path(restored["artwork"]).parent.name, "release.assets")
        self.assertEqual(validate_artwork(restored["artwork"])["mime"], "image/png")

    def test_rejects_invalid_and_duplicate_tracks(self):
        album = self.make_album()
        album["tracks"].append(dict(album["tracks"][0]))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            validate_album(album)
        album = self.make_album()
        album["artwork"] = str(self.root / "missing.png")
        with self.assertRaises(ValueError):
            validate_album(album)

    def test_missing_media_project_reopens_and_reports_on_export(self):
        album = self.make_album()
        missing = self.root / "moved-away.flac"
        album["tracks"][0]["path"] = str(missing)
        saved = save_album(self.root / "needs-relink.falbum", album)
        reopened = load_album(saved)
        self.assertEqual(reopened["tracks"][0]["path"], str(missing))
        with self.assertRaisesRegex(ValueError, "missing audio file"):
            validate_album(reopened)

    def test_imports_unique_media_from_portable_fusion_project_safely(self):
        media = self.root / "project-media.wav"
        media.write_bytes(self.wav.read_bytes())
        project = self.root / "mix.fusion"
        project.write_text(json.dumps({"version": 2, "portable_media": True, "clips": [
            {"path": media.name, "title": "Backing"},
            {"path": media.name, "title": "Duplicate source"},
            {"path": "../outside.wav", "title": "Unsafe"},
        ]}), encoding="utf-8")
        tracks, errors = scan_project_media(project)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]["title"], "Backing")
        self.assertTrue(any("outside" in error for error in errors))

    def test_cancelled_copy_leaves_no_partial_album_folder(self):
        album = self.make_album()
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(InterruptedError):
            export_album_files(album, self.root / "cancelled", cancel, lambda _: None)
        folder = self.root / "cancelled" / "Test Release"
        self.assertFalse(folder.exists())

    def test_metadata_only_export_preserves_source_and_verifies_embedded_art(self):
        source_hash = hashlib.sha256(self.wav.read_bytes()).hexdigest()
        album = self.make_album()
        output = self.root / "exports"
        paths = export_album_files(album, output, threading.Event(), lambda _: None,
                                   playlist=True, cue=False)
        tagged = next(p for p in paths if p.endswith(".wav"))
        self.assertEqual(hashlib.sha256(self.wav.read_bytes()).hexdigest(), source_hash)
        tags = read_tags(tagged)
        self.assertEqual(tags["title"], "Opening")
        self.assertEqual(tags["album"], "Test Release")
        self.assertTrue(embedded_art_matches(tagged, validate_artwork(self.cover)["sha256"]))
        self.assertIn("Album.m3u8", [Path(p).name for p in paths])

    def test_m3u8_cue_and_zip_portable_output(self):
        album = self.make_album()
        # CUE is deliberately supported only for its interoperable WAV/MP3 subset.
        result = export_album_files(album, self.root / "pack", threading.Event(), lambda _: None,
                                    make_zip=True, playlist=True, cue=True)
        names = {Path(p).name for p in result}
        self.assertIn("Album.m3u8", names)
        self.assertIn("Album.cue", names)
        archive = next(Path(p) for p in result if p.endswith(".zip"))
        import zipfile
        with zipfile.ZipFile(archive) as zf:
            self.assertTrue(all(not Path(n).is_absolute() and ".." not in Path(n).parts for n in zf.namelist()))

    def test_tag_writer_round_trip(self):
        values = {"title": "Test", "artist": "Singer", "album": "Album", "track": "1/1"}
        write_tags(self.wav, values, self.cover)
        self.assertEqual(read_tags(self.wav)["title"], "Test")
        self.assertTrue(embedded_art_matches(self.wav, validate_artwork(self.cover)["sha256"]))

    def test_metadata_edits_preserve_decoded_audio_for_supported_containers(self):
        codecs = {"mp3": ["-c:a", "libmp3lame", "-b:a", "128k"],
                  "flac": ["-c:a", "flac"], "ogg": ["-c:a", "libvorbis"],
                  "opus": ["-c:a", "libopus"], "m4a": ["-c:a", "aac"],
                  "wav": ["-c:a", "pcm_s16le"], "aiff": ["-c:a", "pcm_s16be"]}
        for ext, codec in codecs.items():
            with self.subTest(format=ext):
                source = self.root / f"coded-source.{ext}"
                exported = self.root / f"tagged.{ext}"
                subprocess.check_call(["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(self.wav),
                                       *codec, str(source)])
                exported.write_bytes(source.read_bytes())
                before = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(source),
                                                   "-f", "f32le", "-acodec", "pcm_f32le", "-"])
                write_tags(exported, {"title": "Tagged copy", "artist": "Singer",
                                      "album": "Album", "track": "1/1"}, self.cover)
                after = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(exported),
                                                  "-f", "f32le", "-acodec", "pcm_f32le", "-"])
                self.assertEqual(before, after, "tag writing must not decode/re-encode audio")
                self.assertEqual(read_tags(exported)["title"], "Tagged copy")
                self.assertTrue(embedded_art_matches(exported, validate_artwork(self.cover)["sha256"]))

    def test_continuous_master_is_gapless_and_validated(self):
        album = self.make_album()
        second = album_track(self.wav)
        second.update(title="Closer", track="2/2")
        # Use a distinct source path so the album duplicate guard still applies.
        second_path = self.root / "second.wav"
        second_path.write_bytes(self.wav.read_bytes())
        second["path"] = str(second_path)
        album["tracks"].append(second)
        paths = export_album_files(album, self.root / "master", threading.Event(), lambda _: None,
                                   continuous=True, master_format="wav")
        master = next(Path(path) for path in paths if "Continuous" in path)
        duration = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
            "format=duration", "-of", "default=nw=1:nk=1", str(master)], text=True))
        self.assertAlmostEqual(duration, 2.2, delta=.05)

        single = export_album_files(self.make_album(), self.root / "single-master",
                                    threading.Event(), lambda _: None,
                                    continuous=True, master_format="wav")
        single_master = next(Path(path) for path in single if "Continuous" in path)
        self.assertTrue(single_master.is_file())

        crossfaded = export_album_files(album, self.root / "crossfaded-master",
                                        threading.Event(), lambda _: None,
                                        continuous=True, normalize=True, crossfade=.1,
                                        master_format="flac")
        crossfade_master = next(Path(path) for path in crossfaded if "Continuous" in path)
        faded_duration = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
            "format=duration", "-of", "default=nw=1:nk=1", str(crossfade_master)], text=True))
        # Tight delta deliberately: this is the regression guard for a real
        # ffmpeg filter-threading bug (engine.FF's -filter_complex_threads)
        # that silently truncated this exact crossfade+normalize export to
        # roughly half its length -- see engine.py's comment on FF. .08s
        # comfortably covers real encoder/container timing jitter while
        # still catching even a partial truncation.
        self.assertAlmostEqual(faded_duration, 2.1, delta=.08)


if __name__ == "__main__":
    unittest.main()
