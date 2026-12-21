"""Prefabs Online (Internet Archive) extension: logic tests against mocked
API responses (search, metadata, license classification, malformed
responses, download success/cancel/failure, duplicate detection) plus a
1280x720 offscreen UI smoke test for the dialog itself.

No real network access is exercised anywhere in this file; prefabs_online._open
is monkeypatched throughout. No .fskit/private media is involved — this
slice has nothing to do with the Beat Lab kit format.
"""
import json
import os
import tempfile
import threading
import unittest
import wave
from pathlib import Path

profile = tempfile.TemporaryDirectory()
os.environ.update(HOME=profile.name, XDG_CONFIG_HOME=profile.name,
                  QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")

import numpy as np

import prefabs_online as po

RATE = 44100


class FakeResponse:
    """Minimal stand-in for the object urllib.request.urlopen returns,
    supporting the subset this module actually uses: .read(n), .headers,
    and use as a context manager."""

    def __init__(self, data, headers=None):
        self._data = data
        self.headers = headers or {"Content-Length": str(len(data))}

    def read(self, n=None):
        if n is None:
            data, self._data = self._data, b""
            return data
        data, self._data = self._data[:n], self._data[n:]
        return data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _sine_wav(path, freq=220, seconds=0.3, amplitude=12000):
    t = np.arange(round(RATE * seconds)) / RATE
    pcm = (np.sin(2 * np.pi * freq * t) * amplitude).astype("<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(pcm.tobytes())


class SearchTests(unittest.TestCase):
    def test_search_parses_docs_and_joins_list_creators(self):
        payload = {"response": {"docs": [
            {"identifier": "amen-break-loops", "title": "Amen Break Loops",
             "creator": "Various", "licenseurl": ""},
            {"identifier": "cc0-drums", "title": "CC0 Drums",
             "creator": ["A", "B"], "licenseurl": "https://creativecommons.org/publicdomain/zero/1.0/"},
        ]}}
        po._open = lambda url, timeout=20: FakeResponse(json.dumps(payload).encode())
        results = po.search_items("amen break")
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["identifier"], "amen-break-loops")
        self.assertEqual(results[1]["creator"], "A, B")

    def test_search_requires_a_query(self):
        with self.assertRaises(ValueError):
            po.search_items("   ")

    def test_search_rejects_malformed_json(self):
        po._open = lambda url, timeout=20: FakeResponse(b"not json")
        with self.assertRaises(ValueError):
            po.search_items("x")

    def test_search_rejects_unexpected_shape(self):
        po._open = lambda url, timeout=20: FakeResponse(json.dumps({"nope": True}).encode())
        with self.assertRaises(ValueError):
            po.search_items("x")

    def test_search_wraps_network_errors(self):
        def boom(url, timeout=20):
            raise OSError("connection refused")
        po._open = boom
        with self.assertRaises(ValueError):
            po.search_items("x")


class MetadataTests(unittest.TestCase):
    def test_metadata_filters_to_audio_and_classifies_license(self):
        payload = {
            "metadata": {"title": "Amen Break Loops", "creator": "Various",
                        "licenseurl": "https://creativecommons.org/licenses/by-nc/4.0/"},
            "files": [
                {"name": "amen01.wav", "format": "WAVE", "size": "2048000"},
                {"name": "amen01_thumb.jpg", "format": "JPEG", "size": "4000"},
                {"name": "amen02.mp3", "format": "VBR MP3", "size": "notanumber"},
            ],
        }
        po._open = lambda url, timeout=20: FakeResponse(json.dumps(payload).encode())
        detail = po.fetch_item_metadata("amen-break-loops")
        self.assertEqual(detail["license_status"], "noncommercial")
        names = [f["name"] for f in detail["files"]]
        self.assertEqual(names, ["amen01.wav", "amen02.mp3"])
        self.assertIsNone(dict(zip(names, detail["files"]))["amen02.mp3"]["size"])

    def test_metadata_rejects_malformed_json(self):
        po._open = lambda url, timeout=20: FakeResponse(b"not json at all")
        with self.assertRaises(ValueError):
            po.fetch_item_metadata("broken")

    def test_metadata_rejects_missing_files_key(self):
        po._open = lambda url, timeout=20: FakeResponse(json.dumps({"metadata": {}}).encode())
        with self.assertRaises(ValueError):
            po.fetch_item_metadata("broken2")

    def test_license_classification(self):
        self.assertEqual(po.classify_license("")[1], "unverified")
        self.assertEqual(
            po.classify_license("https://creativecommons.org/publicdomain/zero/1.0/")[1],
            "public-domain")
        self.assertEqual(
            po.classify_license("https://creativecommons.org/licenses/by-nc/4.0/")[1],
            "noncommercial")
        self.assertEqual(
            po.classify_license("https://creativecommons.org/licenses/by/4.0/")[1],
            "permissive")
        self.assertEqual(po.classify_license("https://example.com/weird-terms")[1], "unverified")

    def test_unrecognized_or_absent_license_never_called_free(self):
        for url in ("", "https://example.com/all-rights-reserved"):
            label, status = po.classify_license(url)
            self.assertEqual(status, "unverified")
            self.assertNotIn("free", label.casefold())


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = Path(self.tmp.name) / "src.wav"
        _sine_wav(self.src)
        self.body = self.src.read_bytes()

    def tearDown(self):
        self.tmp.cleanup()

    def test_download_success_reports_progress(self):
        po._open = lambda url, timeout=20: FakeResponse(self.body)
        seen = []
        dest = Path(self.tmp.name) / "out.wav"
        result = po.download_item_file("amen-break-loops", "amen01.wav", dest, None, seen.append)
        self.assertTrue(dest.is_file())
        self.assertEqual(dest.read_bytes(), self.body)
        self.assertEqual(result, dest)
        self.assertTrue(any("%" in s for s in seen))
        self.assertFalse(dest.with_suffix(dest.suffix + ".part").exists())

    def test_download_cancellation_leaves_no_partial_file(self):
        po._open = lambda url, timeout=20: FakeResponse(self.body)
        cancel = threading.Event()
        cancel.set()
        dest = Path(self.tmp.name) / "out2.wav"
        with self.assertRaises(InterruptedError):
            po.download_item_file("amen-break-loops", "amen01.wav", dest, cancel, None)
        self.assertFalse(dest.exists())
        self.assertFalse(dest.with_suffix(dest.suffix + ".part").exists())

    def test_download_network_failure_is_a_clear_valueerror(self):
        def boom(url, timeout=20):
            raise OSError("connection refused")
        po._open = boom
        dest = Path(self.tmp.name) / "out3.wav"
        with self.assertRaises(ValueError):
            po.download_item_file("x", "y.wav", dest, None, None)
        self.assertFalse(dest.exists())

    def test_safe_filename_strips_directory_components(self):
        # Path(name).name discards any directory portion before
        # sanitization, so a path-traversal-shaped filename cannot escape
        # the destination directory.
        cleaned = po.safe_filename("my/id", "../../etc/passwd.wav")
        self.assertNotIn("..", cleaned)
        self.assertNotIn("/", cleaned)
        self.assertTrue(cleaned.endswith("passwd.wav"))


class DuplicateDetectionTests(unittest.TestCase):
    """Exercises the same hash-based duplicate check the existing local
    Prefabs store uses, applied to a downloaded file."""

    def test_identical_audio_is_recognized_as_duplicate_by_hash(self):
        from engine import fingerprint
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        one = Path(tmp.name) / "one.wav"
        two = Path(tmp.name) / "two.wav"
        _sine_wav(one, freq=220)
        _sine_wav(two, freq=220)  # bit-identical content, different filename
        self.assertEqual(fingerprint(one), fingerprint(two))


def _run_ui_smoke():
    """1280x720 offscreen UI smoke test: the dialog opens, the empty state
    has no results, a mocked search populates the list, selecting a result
    loads mocked detail with a visible non-commercial warning, and no
    attribute errors occur while wiring signals. This never touches the
    network (po._open is monkeypatched) and never writes outside a temp
    profile directory."""
    from PyQt5.QtTest import QTest
    from fusion import Studio, app, button, row

    application = app()
    studio = Studio()
    studio.show()
    studio.prefs.setValue("addons/prefabsonline/enabled", True)

    search_payload = {"response": {"docs": [
        {"identifier": "amen-break-loops", "title": "Amen Break Loops",
         "creator": "Various", "licenseurl": "https://creativecommons.org/licenses/by-nc/4.0/"},
    ]}}
    item_payload = {
        "metadata": {"title": "Amen Break Loops", "creator": "Various",
                    "licenseurl": "https://creativecommons.org/licenses/by-nc/4.0/"},
        "files": [{"name": "amen01.wav", "format": "WAVE", "size": "2048000"}],
    }

    def fake_open(url, timeout=20):
        if "advancedsearch" in url:
            return FakeResponse(json.dumps(search_payload).encode())
        return FakeResponse(json.dumps(item_payload).encode())

    po._open = fake_open

    dialog = po.PrefabsOnline(studio, button, row)
    dialog.resize(1280, 720)
    dialog.show()
    dialog.activateWindow()
    assert dialog.download_button.isEnabled() is False, "Download must start disabled with no selection"

    dialog.query.setText("amen break")
    dialog.search()

    def ready():
        import time
        until = time.monotonic() + 10
        while studio.busy and time.monotonic() < until:
            QTest.qWait(20)

    ready()
    assert dialog.list.count() == 1, "Mocked search result did not populate the list"
    dialog.list.setCurrentRow(0)
    ready()
    assert dialog.detail is not None, "Mocked item metadata did not load"
    assert "Non-commercial" in dialog.detail_text.toPlainText() or \
           "⚠" in dialog.detail_text.toPlainText(), \
        "CC BY-NC warning must be visibly shown before download"
    assert dialog.download_button.isEnabled() is True
    assert dialog.file_list.count() == 1

    dialog.grab()  # exercise a real paint pass offscreen, 1280x720
    print("Prefabs Online UI: disabled-by-default gating, explicit search, item detail, "
          "and CC BY-NC warning display passed at 1280x720 "
          "(mocked Internet Archive responses only; no real network access)")


class OfflineModeUnchangedTests(unittest.TestCase):
    def test_extension_disabled_by_default(self):
        from PyQt5.QtTest import QTest  # noqa: F401 ensures PyQt is importable here too
        from fusion import Studio, app
        application = app()
        studio = Studio()
        # Other tests in this process may have toggled the setting on their
        # own Studio instance; QSettings persists per-profile, not per
        # instance, so clear it explicitly to assert the true fresh-install
        # default rather than leftover state from an earlier test.
        studio.prefs.remove("addons/prefabsonline/enabled")
        self.assertFalse(studio.addonEnabled("prefabsonline"),
                         "Prefabs Online must be disabled on a fresh install")
        self.assertTrue(studio.addonInstalled("prefabsonline"))


if __name__ == "__main__":
    _run_ui_smoke()
    unittest.main(verbosity=0)
