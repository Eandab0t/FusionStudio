"""Optional, disabled-by-default extension: record a new local WAV from a
microphone input, using the ffmpeg binary this app already depends on and
the existing background-job infrastructure. No new audio engine and no
new package dependency.

Disabled by default: reached only through Studio.showMicRecorder, gated on
Studio.addonEnabled("mic") exactly like every other optional extension, so
a fresh install enables nothing.

No device probing and no microphone access happen until the user explicitly
clicks "Detect input devices" (enumeration only, via `ffmpeg -sources`,
which does not open the device) or "Record" (which does). Opening this
dialog does neither.

Linux input backends supported are whatever the installed ffmpeg actually
provides: PulseAudio (also used by PipeWire's PulseAudio-compatible
server) and ALSA, tried via `ffmpeg -sources <backend>`. If neither
backend is available this is reported plainly rather than guessed at.

Every subprocess call uses an explicit argument list (never a shell
string), so nothing here is vulnerable to shell injection via a device
name or path.
"""
import re
import signal
import subprocess
import time
import wave
from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import Qt, QTimer, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QLineEdit,
    QProgressBar, QFileDialog, QMessageBox,
)

from engine import FF

BACKENDS = ("pulse", "alsa")
DETECT_TIMEOUT = 8
STOP_TIMEOUT = 10
STARTUP_TIMEOUT = 10
RECORDINGS_DIR = Path.home() / ".local/share/fusion-studio/recordings"
_WAV_HEADER_SIZE = 44

_DEVICE_LINE = re.compile(r"^\s+(\S+)\s+\[(.*)\]\s*\([^)]*\)\s*$")


def list_devices(backend, timeout=DETECT_TIMEOUT):
    """Enumerate input devices for one backend via ffmpeg's own -sources
    listing. This only asks ffmpeg to enumerate; it does not open any
    device. Raises ValueError with a clear, specific reason when the
    backend has no server/daemon running or isn't supported, rather than
    silently returning an empty list."""
    try:
        result = subprocess.run(
            ["ffmpeg", "-hide_banner", "-sources", backend],
            capture_output=True, text=True, timeout=timeout,
        )
    except FileNotFoundError as error:
        raise ValueError("ffmpeg is not installed or not on PATH.") from error
    except subprocess.TimeoutExpired as error:
        raise ValueError(f"Timed out asking ffmpeg to list {backend} sources.") from error
    lines = result.stdout.splitlines()
    if any("cannot list sources" in line.casefold() for line in lines):
        reason = next((line.strip() for line in lines if "cannot list sources" in line.casefold()),
                      "Cannot list sources")
        raise ValueError(f"{backend}: {reason} (no {backend} server/daemon appears to be running).")
    devices = []
    for line in lines:
        match = _DEVICE_LINE.match(line)
        if match:
            devices.append({"id": match.group(1), "description": match.group(2)})
    if not devices:
        raise ValueError(f"{backend}: ffmpeg reported no input devices.")
    return devices


def detect_backends():
    """Try every known backend and return (available, errors): available
    maps backend name to its device list; errors maps backend name to the
    reason it could not be used. Never raises — a backend being
    unavailable is a normal, reportable outcome, not a crash."""
    available, errors = {}, {}
    for backend in BACKENDS:
        try:
            available[backend] = list_devices(backend)
        except ValueError as error:
            errors[backend] = str(error)
    return available, errors


def build_record_command(backend, device, destination):
    return FF + ["-f", backend, "-i", device, "-ac", "1", "-ar", "44100", "-y", str(destination)]


class RecordingFailed(Exception):
    pass


def record(backend, device, destination, stop_event, cancel_event, report):
    """Runs ffmpeg as a subprocess, writing to a temporary file beside the
    requested destination, and finalizes atomically on a graceful stop.
    Never touches `destination` itself until the recording is verified as
    a valid, non-empty WAV.

    Raises InterruptedError if cancelled (discarding the partial file,
    matching this app's existing cancellation convention) and
    RecordingFailed with a clear message on any other failure.
    """
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_name(destination.stem + ".recording.wav")
    temp.unlink(missing_ok=True)
    command = build_record_command(backend, device, temp)
    try:
        process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, text=True,
        )
    except FileNotFoundError as error:
        raise RecordingFailed("ffmpeg is not installed or not on PATH.") from error

    # Two phases, both bounded only where it is safe to bound them:
    #
    #   1. "Starting" -- ffmpeg has been launched but has not yet shown any
    #      sign of actually capturing (no growth past the bare WAV header).
    #      This phase has a startup deadline: a device/backend that never
    #      opens (e.g. a nonexistent or unresponsive input) must not hang
    #      the job forever. Bounded by STARTUP_TIMEOUT via a monotonic
    #      deadline, independent of wall-clock changes.
    #   2. "Active" -- capture has been confirmed (the temp file has grown
    #      past the header). From here there is NO time limit: a valid,
    #      ongoing recording must keep going for as long as the user wants,
    #      ended only by their own Stop/Cancel action, cancellation, or the
    #      process exiting on its own.
    #
    # Cancel is checked first every iteration in both phases, so an
    # explicit Cancel during startup behaves exactly like an ordinary
    # cancel (immediate kill), never as a startup-timeout failure.
    started = False
    deadline = time.monotonic() + STARTUP_TIMEOUT
    try:
        try:
            report("Starting input device…")
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    process.kill()
                    process.wait(timeout=STOP_TIMEOUT)
                    raise InterruptedError("Cancelled")
                if stop_event.is_set():
                    break
                if process.poll() is not None:
                    # ffmpeg exited on its own (device error, disconnected
                    # source, etc.) before the user asked it to stop.
                    stderr = process.stderr.read() if process.stderr else ""
                    raise RecordingFailed(
                        f"Recording stopped unexpectedly: {stderr.strip().splitlines()[-1] if stderr.strip() else 'ffmpeg exited'}"
                    )
                if not started:
                    try:
                        grown = temp.stat().st_size > _WAV_HEADER_SIZE
                    except FileNotFoundError:
                        grown = False
                    if grown:
                        started = True
                        report("Recording…")
                    elif time.monotonic() >= deadline:
                        process.kill()
                        process.wait(timeout=STOP_TIMEOUT)
                        raise RecordingFailed(
                            "Input device did not start recording within "
                            f"{STARTUP_TIMEOUT} seconds. Check the selected "
                            "device and backend."
                        )
                time.sleep(0.05)
        except InterruptedError:
            temp.unlink(missing_ok=True)
            raise
        except RecordingFailed:
            temp.unlink(missing_ok=True)
            raise

        # Graceful stop: SIGINT is how ffmpeg finalizes a WAV's RIFF header
        # correctly, rather than leaving a truncated/invalid file.
        try:
            process.send_signal(signal.SIGINT)
            process.wait(timeout=STOP_TIMEOUT)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=STOP_TIMEOUT)

        if not temp.is_file() or temp.stat().st_size == 0:
            temp.unlink(missing_ok=True)
            raise RecordingFailed("No audio was captured. Check the selected device and backend.")
        try:
            with wave.open(str(temp), "rb") as wav:
                frames = wav.getnframes()
        except (OSError, wave.Error) as error:
            temp.unlink(missing_ok=True)
            raise RecordingFailed(f"The recording could not be read back as a valid WAV file: {error}") from error
        if frames == 0:
            temp.unlink(missing_ok=True)
            raise RecordingFailed("The recording contains no audio frames.")
        temp.replace(destination)
        return destination
    finally:
        # Safety net: whatever happened above (including an exception type
        # not explicitly handled), never leave the ffmpeg child running.
        if process.poll() is None:
            process.kill()
            try:
                process.wait(timeout=STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                pass


class MicRecorder(QDialog):
    def __init__(self, studio, button, row):
        super().__init__(studio)
        self.studio = studio
        self.setWindowTitle("Microphone Recorder (optional)")
        self.resize(760, 460)
        self.available = {}
        self._stop_event = None
        self._job_key = None
        self._last_recording = None

        layout = QVBoxLayout(self)
        notice = QLabel(
            "No device is opened until you click Record. Detecting input devices only "
            "asks ffmpeg to list them; it does not access your microphone."
        )
        notice.setWordWrap(True)
        layout.addWidget(notice)

        detect_row = QHBoxLayout()
        detect_row.addWidget(button("Detect input devices…", self.detect))
        self.backend_combo = QComboBox()
        self.backend_combo.setObjectName("micBackend")
        self.backend_combo.currentIndexChanged.connect(self.populate_devices)
        detect_row.addWidget(self.backend_combo)
        self.device_combo = QComboBox()
        self.device_combo.setObjectName("micDevice")
        self.device_combo.currentIndexChanged.connect(self._remember_device)
        detect_row.addWidget(self.device_combo, 1)
        layout.addLayout(detect_row)

        self.status = QLabel("No backend detected yet. Click Detect input devices.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        output_row = QHBoxLayout()
        self.output_path = QLineEdit(self._default_output_path())
        self.output_path.setObjectName("micOutputPath")
        self.output_path.setReadOnly(True)
        output_row.addWidget(self.output_path, 1)
        output_row.addWidget(button("Choose output…", self.choose_output))
        layout.addLayout(output_row)

        self.level = QProgressBar()
        self.level.setObjectName("micLevel")
        self.level.setRange(0, 100)
        self.level.setFormat("Input level")
        self.level.setValue(0)
        layout.addWidget(self.level)
        self._level_timer = QTimer(self)
        self._level_timer.setInterval(300)
        self._level_timer.timeout.connect(self._poll_level)

        controls = QHBoxLayout()
        self.record_button = button("Record", self.start)
        self.record_button.setObjectName("micRecord")
        controls.addWidget(self.record_button)
        self.stop_button = button("Stop", self.stop)
        self.stop_button.setObjectName("micStop")
        self.stop_button.setEnabled(False)
        controls.addWidget(self.stop_button)
        self.cancel_button = button("Cancel", self.cancel)
        self.cancel_button.setObjectName("micCancel")
        self.cancel_button.setEnabled(False)
        controls.addWidget(self.cancel_button)
        layout.addLayout(controls)

        done = QHBoxLayout()
        self.add_library_button = button("Add to Library", self.add_to_library)
        self.add_library_button.setObjectName("micAddLibrary")
        self.add_library_button.setEnabled(False)
        done.addWidget(self.add_library_button)
        self.add_timeline_button = button("Add to Timeline", self.add_to_timeline)
        self.add_timeline_button.setObjectName("micAddTimeline")
        self.add_timeline_button.setEnabled(False)
        done.addWidget(self.add_timeline_button)
        self.open_location_button = button("Open Location", self.open_location)
        self.open_location_button.setObjectName("micOpenLocation")
        self.open_location_button.setEnabled(False)
        done.addWidget(self.open_location_button)
        layout.addLayout(done)

        layout.addWidget(button("Close", self.accept))
        self._restore_settings()

    # -- Output path ----------------------------------------------------
    def _default_output_path(self):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        return str(RECORDINGS_DIR / f"recording-{stamp}.wav")

    def choose_output(self):
        path, _ = QFileDialog.getSaveFileName(self, "Choose recording output", self.output_path.text(),
                                              "WAV audio (*.wav)")
        if path:
            if not path.casefold().endswith(".wav"):
                path += ".wav"
            self.output_path.setText(path)

    # -- Settings persistence (no probing involved) ----------------------
    def _restore_settings(self):
        backend = self.studio.prefs.value("recorder/backend", "", type=str)
        if backend:
            self.status.setText(
                f"Last used backend: {backend}. Click Detect input devices to reconnect."
            )

    def _remember_backend(self):
        if self.backend_combo.currentText():
            self.studio.prefs.setValue("recorder/backend", self.backend_combo.currentText())

    def _remember_device(self):
        data = self.device_combo.currentData()
        if data:
            self.studio.prefs.setValue("recorder/device", data["id"])

    # -- Device detection (explicit action only) -------------------------
    def detect(self):
        self.status.setText("Detecting input devices…")

        def complete(result):
            available, errors = result
            self.available = available
            self.backend_combo.blockSignals(True)
            self.backend_combo.clear()
            for backend in available:
                self.backend_combo.addItem(backend)
            self.backend_combo.blockSignals(False)
            if not available:
                reasons = "; ".join(f"{backend}: {reason}" for backend, reason in errors.items())
                self.status.setText(
                    "No input backend or device is available on this system. " + (reasons or "")
                )
                self.record_button.setEnabled(False)
                return
            self.record_button.setEnabled(True)
            preferred = self.studio.prefs.value("recorder/backend", "", type=str)
            if preferred in available:
                self.backend_combo.setCurrentText(preferred)
            self.populate_devices()
            parts = [f"{len(devices)} device(s) via {backend}" for backend, devices in available.items()]
            if errors:
                parts.append("unavailable: " + ", ".join(errors))
            self.status.setText("; ".join(parts))

        self.studio.job(detect_backends, complete, False, label="Detect input devices")

    def populate_devices(self):
        self._remember_backend()
        backend = self.backend_combo.currentText()
        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        preferred_device = self.studio.prefs.value("recorder/device", "", type=str)
        select_index = 0
        for i, device in enumerate(self.available.get(backend, [])):
            self.device_combo.addItem(f"{device['id']}  ·  {device['description']}", device)
            if device["id"] == preferred_device:
                select_index = i
        if self.device_combo.count():
            self.device_combo.setCurrentIndex(select_index)
        self.device_combo.blockSignals(False)
        self._remember_device()

    # -- Recording --------------------------------------------------------
    def start(self):
        device = self.device_combo.currentData()
        backend = self.backend_combo.currentText()
        if not device or not backend:
            self.status.setText("Detect and select an input device first.")
            return
        destination = Path(self.output_path.text())
        self._stop_event = __import__("threading").Event()
        self.record_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.cancel_button.setEnabled(True)
        for btn in (self.add_library_button, self.add_timeline_button, self.open_location_button):
            btn.setEnabled(False)
        self.status.setText("Recording…")
        self._level_timer.start()
        self._recording_temp = destination.with_name(destination.stem + ".recording.wav")

        def work():
            return record(backend, device["id"], destination, self._stop_event,
                         self.studio.cancel, self.studio._reportJobProgress)

        def finished(_result):
            self.stop_button.setEnabled(False)
            self.cancel_button.setEnabled(False)
            self.record_button.setEnabled(True)
            self._level_timer.stop()
            self.level.setValue(0)

        def complete(result):
            if isinstance(result, InterruptedError):
                self.status.setText("Recording cancelled.")
                return
            if isinstance(result, Exception):
                self.status.setText(str(result))
                return
            self._last_recording = result
            self.output_path.setText(self._default_output_path())
            for btn in (self.add_library_button, self.add_timeline_button, self.open_location_button):
                btn.setEnabled(True)
            self.status.setText(f"Saved: {result}")

        self._job_key = self.studio.job(work, complete, True, finished=finished, label="Microphone recording")

    def stop(self):
        if self._stop_event is not None:
            self._stop_event.set()

    def cancel(self):
        if self._job_key is not None:
            self.studio.cancelJob(self._job_key)

    def _poll_level(self):
        temp = getattr(self, "_recording_temp", None)
        if temp is None or not temp.is_file():
            return
        try:
            size = temp.stat().st_size
            if size <= 44:
                return
            with temp.open("rb") as handle:
                handle.seek(max(44, size - 4096))
                chunk = handle.read()
        except OSError:
            return
        if len(chunk) < 2:
            return
        chunk = chunk[: len(chunk) - (len(chunk) % 2)]
        if not chunk:
            return
        import numpy as np
        samples = np.frombuffer(chunk, dtype="<i2")
        if not len(samples):
            return
        peak = int(np.abs(samples).max())
        self.level.setValue(min(100, round(peak * 100 / 32768)))

    # -- Post-completion actions -------------------------------------------
    def add_to_library(self):
        if self._last_recording is None:
            return
        from engine import analyze
        path = str(self._last_recording)
        studio = self.studio

        def work():
            return analyze(path, cancel=studio.cancel)

        def complete(media):
            if isinstance(media, Exception):
                self.status.setText(f"Could not add to Library: {media}")
                return
            studio.media[media["path"]] = media

            def insert():
                if media["path"] not in studio.d["files"]:
                    studio.d["files"].append(media["path"])

            studio.edit(insert)
            studio.refresh()
            self.status.setText("Added to Library.")

        studio.job(work, complete, True, label="Add recording to Library")

    def add_to_timeline(self):
        if self._last_recording is None:
            return
        self.studio.add([str(self._last_recording)], t=self.studio.posn)
        self.status.setText("Added to Timeline.")

    def open_location(self):
        if self._last_recording is None:
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self._last_recording).parent)))
