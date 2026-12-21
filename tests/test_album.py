import json
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path

from album_tools import render_album, validate_sections
from engine import FF, analyze, clip, graph, sp


class AlbumMakerRender(unittest.TestCase):
    def test_section_validation(self):
        self.assertEqual(validate_sections([{"title": "Intro", "start": 0, "stop": 2}], 3)[0]["title"], "Intro")
        for sections in (
            [], [{"title": "", "start": 0, "stop": 1}],
            [{"title": "Bad", "start": 2, "stop": 1}],
            [{"title": "Bad", "start": 0, "stop": 4}],
        ):
            with self.assertRaises(ValueError):
                validate_sections(sections, 3)

    def test_render_ordered_tracks_and_gapless_master(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.wav"
            sp.check_call(FF + ["-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                                "-ac", "2", str(source)])
            media = analyze(source)
            c = clip(media, 0)
            sections = [
                {"title": "Opening", "start": 0, "stop": 1.25},
                {"title": "Finale", "start": 1.25, "stop": 2.5},
            ]
            with patch("album_tools.graph", wraps=graph) as render_graph:
                results = render_album(root, "wav", 44100, 320, "Test Album", "Test Artist",
                                       sections, [c], -3, True, True, threading.Event(), lambda _: None)
            self.assertEqual(render_graph.call_count, len(sections),
                             "each section should be rendered once for both album outputs")
            self.assertEqual(len(results), 3)
            self.assertTrue((root / "01 - Test Album - Continuous.wav").is_file())
            for index, path in enumerate(results):
                duration = float(subprocess.check_output([
                    "ffprobe", "-v", "error", "-show_entries", "format=duration",
                    "-of", "default=nw=1:nk=1", path], text=True))
                self.assertAlmostEqual(duration, 2.5 if index == 0 else 1.25, delta=.04)

    def test_tags_and_existing_output_are_protected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.wav"
            sp.check_call(FF + ["-f", "lavfi", "-i", "sine=frequency=330:duration=2",
                                "-ac", "2", str(source)])
            c = clip(analyze(source), 0)
            sections = [{"title": "Tagged Cut", "start": 0, "stop": 1.5}]
            out = root / "01 - Tagged Cut.mp3"
            out.write_bytes(b"keep")
            with self.assertRaisesRegex(ValueError, "existing files are protected"):
                render_album(root, "mp3", 44100, 192, "Album", "Artist", sections,
                             [c], -3, True, False, threading.Event(), lambda _: None)
            self.assertEqual(out.read_bytes(), b"keep")
            out.unlink()
            paths = render_album(root, "mp3", 44100, 192, "Album", "Artist", sections,
                                 [c], -3, True, False, threading.Event(), lambda _: None)
            self.assertEqual(len(paths), 1)
            tags = json.loads(subprocess.check_output([
                "ffprobe", "-v", "error", "-show_entries", "format_tags",
                "-of", "json", paths[0]], text=True))["format"]["tags"]
            self.assertEqual(tags.get("album"), "Album")
            self.assertEqual(tags.get("artist"), "Artist")
            self.assertIn("track", tags)

    def test_flac_track_and_continuous_only(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.wav"
            sp.check_call(FF + ["-f", "lavfi", "-i", "sine=frequency=220:duration=2",
                                "-ac", "2", str(source)])
            c = clip(analyze(source), 0)
            sections = [{"title": "Side A", "start": 0, "stop": 1.2},
                        {"title": "Side B", "start": 1.2, "stop": 2}]
            result = render_album(root, "flac", 48000, 320, "Flac Album", "Artist",
                                  sections, [c], -3, False, True, threading.Event(), lambda _: None)
            self.assertEqual([Path(p).suffix for p in result], [".flac"])
            duration = float(subprocess.check_output([
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=nw=1:nk=1", result[0]], text=True))
            self.assertAlmostEqual(duration, 2, delta=.04)
