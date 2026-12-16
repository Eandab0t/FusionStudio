"""A modeless diagnostics dialog. Hardware polling runs off the GUI thread."""
import time
from pathlib import Path
from urllib.parse import urlencode
import ctypes

from PyQt5.QtCore import QEvent, QRect, Qt, QTimer, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QLabel,
                             QMessageBox, QPlainTextEdit, QPushButton, QHBoxLayout,
                             QVBoxLayout)
import engine
from scripts.diagnostics import DURATIONS, SCENARIOS, Recorder, summary, write_bundle


class Diagnostics(QDialog):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        self.recording = None
        self.result = None
        self.scroll_sources = (studio.scroll.viewport(), studio.scroll.horizontalScrollBar(),
                               studio.scroll.verticalScrollBar())
        self.setWindowTitle("Fusion Studio Diagnostics")
        self.resize(640, 500)
        layout = QVBoxLayout(self)
        options = QHBoxLayout()
        self.scenario = QComboBox()
        self.scenario.addItems(SCENARIOS)
        self.duration = QComboBox()
        for seconds, label in zip(DURATIONS, ("30 seconds", "60 seconds", "2 minutes", "5 minutes")):
            self.duration.addItem(label, seconds)
        self.duration.setCurrentIndex(1)
        options.addWidget(self.scenario)
        options.addWidget(self.duration)
        layout.addLayout(options)
        self.status = QLabel("Ready. You can edit and play audio while recording.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Optional notes for your own review. Notes stay in this window.")
        self.notes.setMaximumHeight(72)
        layout.addWidget(self.notes)
        self.preview = QPlainTextEdit(readOnly=True)
        self.preview.setAccessibleName("Diagnostic summary")
        layout.addWidget(self.preview)
        self.start_button = self.button("Start recording", self.start)
        self.stop_button = self.button("Stop recording", self.stop)
        self.actions = [
            self.button("Export diagnostic bundle…", self.export),
            self.button("Copy Report for ChatGPT Work", self.copy),
            self.button("Open GitHub Performance Issue", self.issue),
        ]
        for controls in ([self.start_button, self.stop_button], self.actions):
            row = QHBoxLayout()
            for control in controls:
                row.addWidget(control)
            layout.addLayout(row)
        self.timer = QTimer(self, interval=50)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.update_buttons()

    def button(self, label, action):
        control = QPushButton(label)
        control.setAutoDefault(False)
        control.clicked.connect(action)
        return control

    def update_buttons(self):
        self.start_button.setEnabled(self.recording is None)
        self.stop_button.setEnabled(self.recording is not None and self.studio.diagnostic is not None)
        for control in self.actions:
            control.setEnabled(self.result is not None and self.recording is None)

    def start(self):
        import os
        self.result = None
        self.preview.clear()
        self.recording = Recorder(self.duration.currentData(), self.scenario.currentText(), os.getpid())
        self.studio.diagnostic = self.recording
        engine.diagnostic = self.recording
        self.recording.settings = {
            "eco": self.studio.eco,
            "preview_quality": self.studio.prefs.value("performanceProfile", "Balanced")
            if self.studio.prefs.value("performanceProfile", "Balanced") in
            ("Battery Saver", "Balanced", "High Quality") else "Balanced",
            "device_pixel_ratio": self.studio.tl.devicePixelRatioF(),
            "timeline_zoom_px_per_second": self.studio.tl.zoom,
            "configured_worker_limit": self.studio.manager.pool.maxThreadCount(),
            "playback_timer_ms": self.studio.timer.interval(),
            "audio_backend": None, "audio_sample_rate_hz": None, "audio_device_buffer_frames": None,
            "audio_queue_target_bytes": None,
        }
        self.previous = time.monotonic()
        self.wall_seconds = -1
        for source in self.scroll_sources:
            source.installEventFilter(self)
        self.recording.thread.start()
        self.timer.start()
        self.update_buttons()

    def eventFilter(self, watched, event):
        recorder = self.studio.diagnostic
        if recorder is None:
            return False
        kind = event.type()
        if (kind in (QEvent.Wheel, QEvent.TouchUpdate) or
                (watched is not self.scroll_sources[0] and
                 (kind in (QEvent.MouseButtonPress, QEvent.KeyPress)
                  or kind == QEvent.MouseMove and event.buttons() & Qt.LeftButton))):
            recorder.last_input = "scroll", time.perf_counter()
        return False

    def tick(self):
        now = time.monotonic()
        recorder = self.recording
        if self.studio.diagnostic is recorder:
            recorder.add("event_loop_delay_ms", max(0., (now - self.previous)*1000 - self.timer.interval()))
            second = int(now - recorder.start)
            if self.wall_seconds != second:
                self.wall_seconds = second
                self.status.setText(f"Recording {second} / {recorder.seconds} seconds")
                if self.studio.player:
                    recorder.settings["preview_decoder_threads"] = self.studio.player.decoder_threads or "auto"
                recorder.add("active_background_workers", self.studio.manager.pool.activeThreadCount() + int(self.studio.busy))
                timeline = self.studio.tl
                view = self.studio.scroll.viewport()
                visible = QRect(timeline.mapFromGlobal(view.mapToGlobal(view.rect().topLeft())), view.size())
                clips = self.studio.d["clips"]
                recorder.add("timeline_total_clips", len(clips))
                recorder.add("timeline_visible_clips", sum(visible.intersects(timeline.rect(c)) for c in clips))
                recorder.add("timeline_zoom_px_per_second", timeline.zoom)
                if self.studio.output and recorder.settings["audio_backend"] is None:
                    output = self.studio.output
                    driver = output.s.SDL_GetCurrentAudioDriver
                    driver.restype = ctypes.c_char_p
                    name = driver()
                    from transport import RATE, CAPACITY
                    recorder.settings.update(
                        audio_backend=(name.decode(errors="replace") if name in
                                       (b"pulseaudio", b"pipewire", b"alsa", b"jack", b"sndio", b"dummy",
                                        b"disk", b"oss") else "SDL2"),
                        audio_sample_rate_hz=RATE, audio_device_buffer_frames=1024,
                        audio_queue_target_bytes=CAPACITY,
                    )
            if now - recorder.start >= recorder.seconds:
                self.stop()
        self.previous = now
        if self.studio.diagnostic is None and not recorder.thread.is_alive():
            self.finish()

    def stop(self):
        if self.recording:
            self.studio.diagnostic = None
            engine.diagnostic = None
            for source in self.scroll_sources:
                source.removeEventFilter(self)
            self.recording.stop.set()
            self.status.setText("Finishing the local report…")
            self.update_buttons()

    def finish(self):
        self.timer.stop()
        recorder = self.recording
        elapsed = recorder.series.get("interaction_frame_interval_ms", ())
        recorder.settings["interaction_paint_fps"] = round(1000 * len(elapsed) / sum(elapsed), 2) if elapsed and sum(elapsed) else None
        self.result = recorder.report()
        elapsed_s = self.result["performance"]["elapsed_s"]
        recorder.settings["position_updates_per_recording_second"] = (
            round(recorder.counts.get("playback_position_updates", 0) / elapsed_s, 2) if elapsed_s else None
        )
        self.recording = None
        self.preview.setPlainText(summary(self.result))
        self.status.setText("Recording complete.")
        self.update_buttons()

    def copy(self):
        QApplication.clipboard().setText(summary(self.result))
        self.status.setText("Summary copied.")

    def export(self):
        destination, _ = QFileDialog.getSaveFileName(
            self, "Export diagnostic bundle", "fusion-diagnostics.zip", "Diagnostics (*.zip)"
        )
        if destination:
            path = Path(destination)
            if path.suffix != ".zip":
                path = path.with_suffix(".zip")
            try:
                write_bundle(path, self.result)
            except OSError as error:
                QMessageBox.warning(self, "Export failed", error.strerror or "Choose a new report filename.")

    def issue(self):
        url = "https://github.com/Eandab0t/FusionStudio/issues/new?"
        body = "## Reproduction steps\n\n1. \n\n## Expected and actual behavior\n\n\n" + summary(self.result)
        QDesktopServices.openUrl(QUrl(url + urlencode({"title": "Timeline performance diagnostic", "body": body})))
