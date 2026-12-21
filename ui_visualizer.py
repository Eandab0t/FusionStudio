"""Optional visualization using the audio already queued for playback."""
import math
from pathlib import Path

import numpy as np
from PyQt5.QtCore import QPointF, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PyQt5.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from engine import end, graph
import jobs
from ui_design import TOKENS

STYLES = ("Circular spectrum", "Radial bars", "Linear bars", "Mirrored waveform",
          "Pulse rings", "Geometric pulse", "Circular wave")

# How far (in degrees) the restrained hue sweep drifts from the user's chosen
# accent color at the last band -- small enough to stay one recognizable hue
# family, not a rainbow cycle.
HUE_SWEEP_RANGE = 36


def audio_features(pcm):
    """A bounded snapshot of stereo signed 16-bit PCM, sampled just before SDL."""
    stereo = np.frombuffer(pcm[-4096:], dtype="<i2").reshape(-1, 2)
    if not len(stereo):
        return np.zeros(32), np.zeros(96), 0
    mono = stereo.mean(axis=1) / 32768
    spectrum = np.abs(np.fft.rfft(mono * np.hanning(len(mono)), n=1024)) / 256
    bands = np.array([np.max(part) for part in np.array_split(spectrum[1:], 32)])
    waveform = mono[::max(1, len(mono)//96)][:96]
    return np.clip(bands * 4, 0, 1), waveform, float(np.sqrt(np.mean(mono**2)))


def video_graph(clips, gain, duration, waveform, color):
    args = graph(clips, gain, stop=duration, offline=True)
    index = args.index("-filter_complex") + 1
    tint = color.lstrip("#")
    if waveform:
        effect = f"showwaves=s=960x540:mode=cline:rate=24:colors=0x{tint}"
    else:
        effect = f"showfreqs=s=960x540:mode=bar:fscale=log:ascale=sqrt:rate=24:colors=0x{tint}"
    args[index] += (f";[out]apad,atrim=duration={duration},asplit[audio][vis];"
                    f"[vis]apad=pad_dur=0.25,{effect},setpts=PTS-STARTPTS,fps=24,"
                    f"trim=duration={duration},format=yuv420p[video]")
    args[args.index("[out]")] = "[audio]"
    args += ["-map", "[video]"]
    return args


class Preview(QWidget):
    def __init__(self, controls):
        super().__init__(controls)
        self.controls = controls
        self.setMinimumSize(340, 250)

    def paintEvent(self, event):
        c = self.controls
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(c.background))
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(c.color), 2))
        w, h = self.width(), self.height()
        cx, cy = w / 2, h * (0.33, 0.5, 0.67)[c.position.currentIndex()]
        span = min(w, h) * c.scale.value() / 300
        bands = np.clip(c.bands * c.sensitivity.value()/100, 0, 1)
        style = c.styles.currentIndex()
        if style == 2:
            dx = w / (len(bands) + 2)
            for i, band in enumerate(bands, 1):
                p.drawLine(QPointF(i*dx, cy+span/2), QPointF(i*dx, cy+span/2-band*span))
        elif style == 3:
            points = [QPointF(i*w/max(1, len(c.waveform)-1), cy+value*span)
                      for i, value in enumerate(c.waveform)]
            for y in (-1, 1):
                p.drawPolyline(QPolygonF([QPointF(point.x(), cy+y*(point.y()-cy)) for point in points]))
        else:
            p.save()
            p.translate(cx, cy)
            p.rotate(c.rotation.value())
            if style in (0, 6):
                # Pulsing center disc: radius breathes with the existing
                # overall audio level, same signal already driving "Pulse
                # rings"/"Geometric pulse" -- no new audio analysis needed.
                p.save()
                disc = QColor(c.color)
                disc.setAlpha(70)
                p.setBrush(disc)
                p.setPen(Qt.NoPen)
                p.drawEllipse(QPointF(), span * (.16 + c.level * .22), span * (.16 + c.level * .22))
                p.restore()
            if style < 2:
                base_hue = QColor(c.color).hue()
                round_pen = QPen(QColor(c.color), 2)
                round_pen.setCapStyle(Qt.RoundCap)
                for i, band in enumerate(bands):
                    p.save()
                    p.rotate(i * 360 / len(bands))
                    start = span / 2 if style == 0 else span / 4
                    if style == 0 and base_hue >= 0:
                        # Restrained hue sweep: drifts a few tens of degrees
                        # across the ring, staying in the chosen color's
                        # family rather than cycling the full spectrum.
                        drift = HUE_SWEEP_RANGE * i / max(1, len(bands) - 1)
                        tint = QColor(c.color)
                        tint.setHsv((base_hue + round(drift)) % 360, tint.saturation(), tint.value())
                        round_pen.setColor(tint)
                    p.setPen(round_pen)
                    p.drawLine(QPointF(0, -start), QPointF(0, -(start+band*span*.55)))
                    p.restore()
            elif style == 4:
                for i in range(1, 4):
                    radius = span * (i*.24 + c.level*.6)
                    p.drawEllipse(QPointF(), radius, radius)
            elif style == 5:
                radius = span * (.38 + c.level)
                p.drawPolygon(QPolygonF([QPointF(radius*math.cos(i*math.tau/6),
                                                radius*math.sin(i*math.tau/6))
                                         for i in range(6)]))
            else:
                # Circular wave: one smooth closed curve traced through the
                # same 32 band values "Circular spectrum" draws as spokes,
                # via quadratic segments through each point's own midpoint
                # (the classic smooth-closed-polygon trick) instead of sharp
                # vertices.
                n = len(bands)
                pts = [QPointF((span/2 + band*span*.55) * math.sin(i*math.tau/n),
                               -(span/2 + band*span*.55) * math.cos(i*math.tau/n))
                       for i, band in enumerate(bands)]
                path = QPainterPath()
                mid = lambda a, b: QPointF((a.x()+b.x())/2, (a.y()+b.y())/2)
                path.moveTo(mid(pts[-1], pts[0]))
                for i in range(n):
                    path.quadTo(pts[i], mid(pts[i], pts[(i+1) % n]))
                fill = QColor(c.color)
                fill.setAlpha(50)
                p.setBrush(fill)
                wave_pen = QPen(QColor(c.color), 2)
                wave_pen.setJoinStyle(Qt.RoundJoin)
                p.setPen(wave_pen)
                p.drawPath(path)
            p.restore()
        p.setFont(QFont("DejaVu Sans", 10))
        p.setPen(QColor(TOKENS["text"]))
        p.drawText(14, 23, c.overlay.text()[:80])
        if c.logo.isChecked():
            p.drawPixmap(w - 50, 12, c.studio.defaultIcon.pixmap(36, 36))


class Visualizer(QDialog):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        self.setWindowTitle("Audio Visualizer")
        self.resize(780, 420)
        self.color = TOKENS["blue"]
        self.background = TOKENS["canvas"]
        self.pcm = b""
        self.bands, self.waveform, self.level = audio_features(b"")
        self.styles = QComboBox()
        self.styles.addItems(STYLES)
        self.position = QComboBox()
        self.position.addItems(["Upper", "Center", "Lower"])
        self.position.setCurrentIndex(1)
        self.logo = QCheckBox("Show Fusion Studio logo")
        self.overlay = QLineEdit()
        self.overlay.setMaxLength(80)
        self.scale = self.control(30, 140, 100, " %")
        self.rotation = self.control(-180, 180, 0, "°")
        self.sensitivity = self.control(10, 400, 100, " %")
        self.smoothing = self.control(0, 95, 50, " %")
        self.canvas = Preview(self)
        for field in (self.scale, self.rotation, self.sensitivity, self.smoothing):
            field.valueChanged.connect(self.canvas.update)
        self.styles.currentIndexChanged.connect(self.canvas.update)
        self.overlay.textChanged.connect(self.canvas.update)
        self.logo.toggled.connect(self.canvas.update)
        self.position.currentIndexChanged.connect(self.canvas.update)
        root = QVBoxLayout(self)
        body = QHBoxLayout()
        body.addWidget(self.canvas, 1)
        controls = QFormLayout()
        controls.addRow("Preset", self.styles)
        controls.addRow("Scale", self.scale)
        controls.addRow("Rotation", self.rotation)
        controls.addRow("Sensitivity", self.sensitivity)
        controls.addRow("Smoothing", self.smoothing)
        controls.addRow("Position", self.position)
        controls.addRow("Preview text", self.overlay)
        controls.addRow(self.logo)
        color = QPushButton("Pick color…")
        color.clicked.connect(lambda: self.choose_color("color"))
        controls.addRow(color)
        background = QPushButton("Background…")
        background.clicked.connect(lambda: self.choose_color("background"))
        controls.addRow(background)
        body.addLayout(controls)
        root.addLayout(body, 1)
        actions = QHBoxLayout()
        for name, callback in (("Play mix", self.play), ("Stop", self.stop),
                               ("Export spectrum MP4…", lambda: self.export(False)),
                               ("Export waveform MP4…", lambda: self.export(True))):
            button = QPushButton(name)
            button.clicked.connect(lambda checked, fn=callback: fn())
            actions.addWidget(button)
        root.addLayout(actions)
        self.status = QLabel("MP4 export uses FFmpeg’s linear spectrum or waveform and the selected color. Other controls apply to preview only.")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.timer = QTimer(self, interval=100)
        self.timer.timeout.connect(self.tick)
        self.preview_player = None

    @staticmethod
    def control(low, high, value, suffix):
        control = QSpinBox()
        control.setRange(low, high)
        control.setValue(value)
        control.setSuffix(suffix)
        return control

    def choose_color(self, field):
        selected = QColorDialog.getColor(QColor(getattr(self, field)), self)
        if selected.isValid():
            setattr(self, field, selected.name())
            self.canvas.update()

    def sample(self, data):
        self.pcm = data[-4096:]

    def play(self):
        self.stop()
        self.studio.stop(False)
        try:
            self.studio.play()
        except (OSError, ValueError, RuntimeError) as exc:
            self.status.setText(str(exc))
            return
        if self.studio.player:
            self.preview_player = self.studio.player
            self.studio.output.monitor = self.sample
            self.timer.start(150 if self.studio.eco else 100)

    def tick(self):
        if not self.isVisible() or self.isMinimized() or self.studio.player is not self.preview_player:
            self.stop()
            return
        incoming, self.waveform, self.level = audio_features(self.pcm)
        smoothing = self.smoothing.value()/100
        self.bands = smoothing*self.bands + (1-smoothing)*incoming
        self.canvas.update()

    def stop(self):
        self.timer.stop()
        if self.preview_player is not None:
            if self.studio.output is not None:
                self.studio.output.monitor = None
            if self.studio.player is self.preview_player:
                self.studio.stop(False)
            self.preview_player = None
        self.pcm = b""
        self.bands, self.waveform, self.level = audio_features(b"")
        self.canvas.update()

    def done(self, result):
        self.stop()
        super().done(result)

    def hideEvent(self, event):
        # Stop visualization work (FFT, repaint) the moment this workspace
        # becomes inactive, rather than waiting up to one tick interval for
        # the existing isVisible() check in tick() to notice.
        self.stop()
        super().hideEvent(event)

    def changeEvent(self, event):
        if event.type() == event.WindowStateChange and self.isMinimized():
            self.stop()
        super().changeEvent(event)

    def export(self, waveform):
        if self.studio.busy:
            self.status.setText("Finish the active job before exporting.")
            return
        clips = self.studio.audible()
        duration = max(map(end, clips), default=0)
        if not duration:
            self.status.setText("Add an audible clip first.")
            return
        destination = QFileDialog.getSaveFileName(self, "Export audio visualization", "mix.mp4",
                                                   "MP4 video (*.mp4)")[0]
        if not destination:
            return
        if Path(destination).suffix.lower() != ".mp4":
            destination += ".mp4"
        args = video_graph(clips, self.studio.d["master"], duration, waveform, self.color)
        options = ["-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast",
                   "-c:a", "aac", "-shortest", "-movflags", "+faststart"]
        self.studio.job(lambda: jobs.export(destination, args, options, duration,
                                            self.studio.cancel, self.studio.progress.emit),
                        lambda _: self.studio.msg.setText("Exported " + destination), True)
