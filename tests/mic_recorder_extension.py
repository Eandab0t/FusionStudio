"""Tests for the optional Microphone Recorder extension (mic_recorder.py).

Everything here uses synthetic/mocked audio and a fake ffmpeg subprocess --
never a real microphone, never an unbounded real capture. Device
*enumeration* (`ffmpeg -sources <backend>`) is real and known to return
promptly (confirmed by direct testing), but no test here launches a real
*recording* subprocess: that would depend on hardware this environment does
not have and could hang, which is exactly the hazard this file guards
against for mic_recorder.py's own record() loop.
"""
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path

_profile = tempfile.TemporaryDirectory()
os.environ.update(HOME=_profile.name, XDG_CONFIG_HOME=_profile.name,
                  QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mic_recorder as mic
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QDialog


RATE = 44100


def _sine_wav(path, seconds=0.25, freq=220, rate=RATE):
    t = np.arange(int(seconds * rate)) / rate
    pcm = (np.sin(2 * np.pi * freq * t) * 12000).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        w.writeframes(pcm.tobytes())


class _FakeStderr:
    def __init__(self, text=""):
        self._text = text

    def read(self):
        return self._text


class _FakeCompleted:
    def __init__(self, stdout):
        self.stdout = stdout


class InstantReadyProcess:
    """A fake ffmpeg: the output file is already a valid, non-silent WAV
    the moment the process is constructed (as if capture started
    immediately), and it finalizes cleanly on SIGINT."""

    def __init__(self, cmd, **kw):
        self.dest = Path(cmd[-1])
        self._returncode = None
        self.stderr = _FakeStderr()
        _sine_wav(self.dest)

    def poll(self):
        return self._returncode

    def send_signal(self, sig):
        if sig == signal.SIGINT:
            self._returncode = 0

    def kill(self):
        self._returncode = -9

    def wait(self, timeout=None):
        return self._returncode


class NeverReadyProcess:
    """A fake ffmpeg that never writes any audio and never exits:
    exercises the startup-timeout path."""

    def __init__(self, cmd, **kw):
        self._returncode = None
        self.stderr = _FakeStderr()

    def poll(self):
        return self._returncode

    def send_signal(self, sig):
        pass

    def kill(self):
        self._returncode = -9

    def wait(self, timeout=None):
        if self._returncode is None:
            raise subprocess.TimeoutExpired(["ffmpeg"], timeout)
        return self._returncode


class ImmediateFailProcess:
    """A fake ffmpeg that exits immediately with an error, as when the
    requested device/backend does not exist."""

    def __init__(self, cmd, message="No such device", **kw):
        self._returncode = 1
        self.stderr = _FakeStderr(f"alsa: cannot open audio device: {message}\n")

    def poll(self):
        return self._returncode

    def send_signal(self, sig):
        pass

    def kill(self):
        pass

    def wait(self, timeout=None):
        return self._returncode


class ListDevicesTests(unittest.TestCase):
    def setUp(self):
        self._real_run = subprocess.run
        self.addCleanup(lambda: setattr(subprocess, "run", self._real_run))

    def test_parses_alsa_sources(self):
        subprocess.run = lambda cmd, **kw: _FakeCompleted(
            "Auto-detected sources for alsa:\n"
            "  null [Discard all samples (playback) or generate zero samples (capture)] (none)\n"
            "  hw:0,0 [USB Mic] (capture)\n"
        )
        self.assertEqual(
            mic.list_devices("alsa"),
            [
                {"id": "null", "description": "Discard all samples (playback) or generate zero samples (capture)"},
                {"id": "hw:0,0", "description": "USB Mic"},
            ],
        )

    def test_backend_unavailable_raises_clear_error(self):
        subprocess.run = lambda cmd, **kw: _FakeCompleted(
            "Auto-detected sources for pulse:\nCannot list sources: Generic error in an external library\n"
        )
        with self.assertRaises(ValueError):
            mic.list_devices("pulse")

    def test_zero_devices_raises(self):
        subprocess.run = lambda cmd, **kw: _FakeCompleted("Auto-detected sources for alsa:\n")
        with self.assertRaises(ValueError):
            mic.list_devices("alsa")

    def test_missing_ffmpeg_raises(self):
        def fake(cmd, **kw):
            raise FileNotFoundError("ffmpeg")
        subprocess.run = fake
        with self.assertRaises(ValueError):
            mic.list_devices("alsa")

    def test_timeout_raises(self):
        def fake(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout", 8))
        subprocess.run = fake
        with self.assertRaises(ValueError):
            mic.list_devices("alsa")


class RecordTests(unittest.TestCase):
    def setUp(self):
        self._real_popen = subprocess.Popen
        self.addCleanup(lambda: setattr(subprocess, "Popen", self._real_popen))
        self._real_startup_timeout = mic.STARTUP_TIMEOUT
        self.addCleanup(lambda: setattr(mic, "STARTUP_TIMEOUT", self._real_startup_timeout))
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _dest(self, name):
        return Path(self.tmp.name) / name

    def test_graceful_stop_finalizes_non_silent_wav(self):
        subprocess.Popen = lambda cmd, **kw: InstantReadyProcess(cmd, **kw)
        dest = self._dest("take1.wav")
        stop_event = threading.Event()
        threading.Timer(0.1, stop_event.set).start()
        result = mic.record("alsa", "hw:0,0", dest, stop_event, None, lambda t: None)
        self.assertEqual(result, dest)
        self.assertTrue(dest.is_file())
        with wave.open(str(dest), "rb") as wav:
            self.assertGreater(wav.getnframes(), 0)
        self.assertFalse(dest.with_name(dest.stem + ".recording.wav").exists())

    def test_cancellation_leaves_no_file(self):
        subprocess.Popen = lambda cmd, **kw: InstantReadyProcess(cmd, **kw)
        dest = self._dest("take2.wav")
        cancel_event = threading.Event()
        cancel_event.set()
        with self.assertRaises(InterruptedError):
            mic.record("alsa", "hw:0,0", dest, threading.Event(), cancel_event, lambda t: None)
        self.assertFalse(dest.exists())
        self.assertFalse(dest.with_name(dest.stem + ".recording.wav").exists())

    def test_device_absent_raises_recording_failed(self):
        subprocess.Popen = lambda cmd, **kw: ImmediateFailProcess(cmd, **kw)
        dest = self._dest("take3.wav")
        with self.assertRaises(mic.RecordingFailed):
            mic.record("alsa", "hw:9,0", dest, threading.Event(), None, lambda t: None)
        self.assertFalse(dest.exists())

    def test_missing_ffmpeg_raises_recording_failed(self):
        def fake(cmd, **kw):
            raise FileNotFoundError("ffmpeg")
        subprocess.Popen = fake
        dest = self._dest("take4.wav")
        with self.assertRaises(mic.RecordingFailed):
            mic.record("alsa", "hw:0,0", dest, threading.Event(), None, lambda t: None)

    def test_startup_timeout_fires_without_hanging(self):
        # A device/backend that never produces data and never exits must
        # not hang the recording job forever -- this is the fix for the
        # deadlock hazard identified in this extension.
        mic.STARTUP_TIMEOUT = 0.3
        subprocess.Popen = lambda cmd, **kw: NeverReadyProcess(cmd, **kw)
        dest = self._dest("never.wav")
        t0 = time.monotonic()
        with self.assertRaises(mic.RecordingFailed) as ctx:
            mic.record("alsa", "hw:0,0", dest, threading.Event(), None, lambda t: None)
        elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 3, "startup-timeout did not fire promptly")
        self.assertIn("did not start", str(ctx.exception))
        self.assertFalse(dest.exists())

    def test_explicit_cancel_during_startup_preempts_timeout(self):
        # Cancel must win immediately even while still in the "starting"
        # phase, rather than waiting for (or being confused with) the
        # startup-timeout failure.
        mic.STARTUP_TIMEOUT = 5
        subprocess.Popen = lambda cmd, **kw: NeverReadyProcess(cmd, **kw)
        dest = self._dest("cancelled_startup.wav")
        cancel_event = threading.Event()
        threading.Timer(0.15, cancel_event.set).start()
        t0 = time.monotonic()
        with self.assertRaises(InterruptedError):
            mic.record("alsa", "hw:0,0", dest, threading.Event(), cancel_event, lambda t: None)
        elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 2, "cancel during startup took too long")
        self.assertFalse(dest.exists())

    def test_active_recording_has_no_overall_time_cap(self):
        # Once capture is confirmed active (file growing past the WAV
        # header), the recording must keep going regardless of how long
        # that takes -- there is deliberately no maximum-duration cap on
        # a valid, active recording. This recording runs well past the
        # (shortened) STARTUP_TIMEOUT and must still finalize correctly.
        mic.STARTUP_TIMEOUT = 0.3

        class DelayedStartProcess:
            def __init__(self, cmd, **kw):
                self.dest = Path(cmd[-1])
                self._returncode = None
                self.stderr = _FakeStderr()
                self._stop_writing = threading.Event()

                def writer():
                    time.sleep(0.15)
                    _sine_wav(self.dest, seconds=0.05)
                    while not self._stop_writing.is_set():
                        time.sleep(0.1)

                self._thread = threading.Thread(target=writer)
                self._thread.start()

            def poll(self):
                return self._returncode

            def send_signal(self, sig):
                if sig == signal.SIGINT:
                    self._stop_writing.set()
                    self._thread.join(timeout=2)
                    self._returncode = 0

            def kill(self):
                self._stop_writing.set()
                self._returncode = -9

            def wait(self, timeout=None):
                return self._returncode

        subprocess.Popen = lambda cmd, **kw: DelayedStartProcess(cmd, **kw)
        dest = self._dest("long_active.wav")
        stop_event = threading.Event()
        threading.Timer(0.8, stop_event.set).start()  # well past STARTUP_TIMEOUT
        t0 = time.monotonic()
        result = mic.record("alsa", "hw:0,0", dest, stop_event, None, lambda t: None)
        elapsed = time.monotonic() - t0
        self.assertGreater(elapsed, 0.7, "recording was cut short by a hidden overall timeout")
        self.assertTrue(dest.is_file())
        with wave.open(str(dest), "rb") as wav:
            self.assertGreater(wav.getnframes(), 0)


def _run_ui_smoke():
    """Constructs the real Studio and MicRecorder dialog offscreen at
    1280x720 and drives a mocked device-detect + synthetic record/stop,
    confirming no device probing happens before explicit user action."""
    import fusion

    application = fusion.app()
    studio = fusion.Studio()
    try:
        # Fresh install: the extension is disabled by default.
        studio.prefs.remove("addons/mic/enabled")
        assert studio.addonEnabled("mic") is False, "mic extension must be disabled by default"

        # No probing before the dialog is opened or Detect is clicked.
        probe_calls = []
        real_run = subprocess.run

        def tracking_run(cmd, **kw):
            probe_calls.append(cmd)
            return real_run(cmd, **kw)
        subprocess.run = tracking_run

        studio.prefs.setValue("addons/mic/enabled", True)
        studio.showMicRecorder()
        dialog = studio.findChild(QDialog, "micRecorderDialog")
        assert dialog is not None, "MicRecorder dialog did not open"
        dialog.resize(1280, 720)
        assert probe_calls == [], "opening the dialog must not probe devices"

        # Explicit Detect click (mocked to avoid depending on real hardware):
        # populate the combo and availability map the same way complete()
        # inside detect() would, then let the dialog's own populate_devices()
        # fill the device list.
        dialog.available = {"alsa": [{"id": "hw:0,0", "description": "Synthetic Mic"}]}
        dialog.backend_combo.blockSignals(True)
        dialog.backend_combo.clear()
        dialog.backend_combo.addItem("alsa")
        dialog.backend_combo.blockSignals(False)
        dialog.populate_devices()
        assert dialog.device_combo.count() == 1, "device combo was not populated"

        # Drive a synthetic record/stop cycle through the dialog's own
        # record()/stop() using a mocked subprocess, verifying the UI
        # reaches the post-completion state.
        subprocess.Popen = lambda cmd, **kw: InstantReadyProcess(cmd, **kw)
        dialog.output_path.setText(str(Path(studio.prefs.fileName()).parent / "ui_smoke_take.wav"))
        dialog.start()
        for _ in range(100):
            if not dialog.record_button.isEnabled() and dialog.stop_button.isEnabled():
                break
            QTest.qWait(20)
        dialog.stop()
        for _ in range(150):
            if dialog.add_library_button.isEnabled():
                break
            QTest.qWait(20)
        assert dialog.add_library_button.isEnabled(), "recording did not complete successfully in the UI"
        dialog.grab()  # force a real offscreen paint pass
        subprocess.run = real_run
    finally:
        studio.close()


if __name__ == "__main__":
    _run_ui_smoke()
    unittest.main(verbosity=0)
