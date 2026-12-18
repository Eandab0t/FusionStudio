"""Compare the production beat grids against cached source waveforms."""
import copy
import math
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QPainter
from PyQt5.QtWidgets import (
    QCheckBox, QDialog, QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton,
    QVBoxLayout, QWidget,
)

from engine import align, anchor, end, sync
from ui_design import TOKENS


class WaveformCompare(QWidget):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setMinimumHeight(200)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(TOKENS["canvas"]))
        left, stop = self.view.window_range()
        width = max(1, self.width() - 20)
        scale = width / (stop - left)
        for index, item in enumerate(self.view.comparison()):
            media = self.view.studio.media.get(item["path"], {})
            center = self.height() * (1 + 2 * index) // 4
            p.setPen(QColor(TOKENS["text"]))
            p.drawText(10, center - self.height() // 5,
                       media.get("title", Path(item["path"]).stem)[:60])
            p.setPen(QColor(TOKENS["blue" if index == 0 else "plum"]))
            peaks = media.get("peaks", ())
            if peaks and media.get("duration"):
                for x in range(0, width, 2):
                    t = left + x / scale
                    if item["start"] <= t < end(item):
                        source = item["src"] + (t - item["start"]) * item["speed"]
                        peak = min(len(peaks) - 1, int(source / media["duration"] * len(peaks)))
                        h = round(min(1, peaks[peak]) * self.height() / 6)
                        p.drawLine(x + 10, center - h, x + 10, center + h)
            if item["bpm"]:
                step = 60 / (item["bpm"] * item["speed"])
                first = anchor(item)
                beat = math.ceil((max(left, item["start"]) - first) / step)
                while first + beat * step < min(stop, end(item)):
                    x = round(10 + (first + beat*step - left) * scale)
                    p.setPen(QColor(TOKENS["amber"] if beat % 4 == 0 else TOKENS["border"]))
                    p.drawLine(x, center - 34, x, center + 34)
                    beat += 1


class Alignment(QDialog):
    def __init__(self, studio, reference, incoming, proposal=None):
        super().__init__(studio)
        self.studio, self.session = studio, studio.session
        self.reference = copy.deepcopy(reference)
        self.original = copy.deepcopy(incoming)
        self.draft = copy.deepcopy(incoming)
        if proposal:
            self.draft.update(proposal)
        self.preview_player = None
        self.setWindowTitle("Beat Alignment")
        self.resize(830, 420)
        layout = QVBoxLayout(self)
        self.before = QCheckBox("Show original timing")
        self.before.toggled.connect(self.refresh)
        navigation = QHBoxLayout()
        navigation.addWidget(self.before)
        self.center = QDoubleSpinBox()
        self.center.setRange(0, max(end(reference), end(incoming)))
        self.center.setValue(max(reference["start"], incoming["start"]) + 3.25)
        self.center.setSuffix(" s")
        self.center.setAccessibleName("Waveform view center")
        navigation.addWidget(QLabel("Center"))
        navigation.addWidget(self.center)
        self.span = QDoubleSpinBox()
        self.span.setRange(2, 30)
        self.span.setValue(8)
        self.span.setSuffix(" s")
        self.span.setAccessibleName("Waveform view span")
        navigation.addWidget(QLabel("Span"))
        navigation.addWidget(self.span)
        layout.addLayout(navigation)
        self.waveform = WaveformCompare(self)
        layout.addWidget(self.waveform, 1)
        for control in (self.center, self.span):
            control.valueChanged.connect(lambda _: self.waveform.update())
        self.info = QLabel()
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        controls = QHBoxLayout()
        for label, action in (
            ("Match tempo", self.match), ("Align beat", lambda: self.align(1)),
            ("Align downbeat", lambda: self.align(4)), ("½ BPM", lambda: self.tempo(.5)),
            ("2× BPM", lambda: self.tempo(2)), ("Reset", self.reset),
        ):
            control = QPushButton(label)
            control.clicked.connect(lambda checked, fn=action: fn())
            controls.addWidget(control)
        layout.addLayout(controls)
        lower = QHBoxLayout()
        self.nudge = QDoubleSpinBox()
        self.nudge.setRange(-1000, 1000)
        self.nudge.setSuffix(" ms")
        self.nudge.setAccessibleName("Timing nudge")
        lower.addWidget(QLabel("Nudge"))
        lower.addWidget(self.nudge)
        self.first_beat = QDoubleSpinBox()
        self.first_beat.setDecimals(3)
        self.first_beat.setRange(0, 86400)
        self.first_beat.setValue(self.draft["offset"])
        self.first_beat.setSuffix(" s")
        self.first_beat.setAccessibleName("First beat in source")
        self.first_beat.valueChanged.connect(self.change_first_beat)
        form = QHBoxLayout()
        form.addWidget(QLabel("Incoming first beat"))
        form.addWidget(self.first_beat)
        form.addStretch()
        layout.addLayout(form)
        for label, action in (
            ("Apply nudge", self.shift), ("Audition loop", self.audition),
            ("Stop", self.stop), ("Apply to clip", self.commit),
        ):
            control = QPushButton(label)
            control.clicked.connect(lambda checked, fn=action: fn())
            lower.addWidget(control)
        layout.addLayout(lower)
        self.refresh()

    def comparison(self):
        return self.reference, self.original if self.before.isChecked() else self.draft

    def window_range(self):
        span = self.span.value()
        left = max(0, self.center.value() - span / 2)
        return left, left + span

    def refresh(self):
        a, b = self.comparison()
        if not a["bpm"] or not b["bpm"]:
            self.info.setText("Set each clip's source BPM and first beat in Studio before matching.")
        else:
            target = 60 / (a["bpm"] * a["speed"])
            step = 60 / (b["bpm"] * b["speed"])
            lo, hi = max(a["start"], b["start"]), min(end(a), end(b))
            beat = math.ceil((lo-anchor(b))/step)
            offsets = []
            for bar in range(3):
                tick = anchor(b) + (beat + 4*bar) * step
                if tick < hi:
                    delta = (tick-anchor(a)+target/2) % target - target/2
                    offsets.append(f"{delta * 1000:+.0f} ms")
            self.info.setText(
                f"Reference {60/target:.2f} BPM · Incoming {60/step:.2f} BPM · "
                + ("Grid offsets across overlap: " + ", ".join(offsets)
                   if offsets else "Clips have no shared grid points.")
                + "  Verify against the audio. These are constant-tempo grid estimates."
            )
        self.waveform.update()

    def match(self):
        if self.reference["bpm"] and self.draft["bpm"]:
            tempo = self.reference["bpm"] * self.reference["speed"]
            speed = tempo / self.draft["bpm"]
            if not .05 <= speed <= 20:
                return
            sync(self.draft, tempo, anchor(self.reference))
            self.draft.update(lock=True, sync=False)
            self.refresh()

    def align(self, beats):
        if self.reference["bpm"] and self.draft["bpm"]:
            align(self.draft, self.reference["bpm"]*self.reference["speed"],
                  anchor(self.reference), beats)
            self.refresh()

    def tempo(self, factor):
        new = self.draft["bpm"] * factor
        if 0 < new <= 600:
            self.draft.update(bpm=new, sync=False)
            self.refresh()

    def change_first_beat(self, position):
        self.draft["offset"] = position
        self.refresh()

    def shift(self):
        self.draft["start"] = max(0, min(86400, self.draft["start"] + self.nudge.value()/1000))
        self.refresh()

    def reset(self):
        self.draft = copy.deepcopy(self.original)
        self.first_beat.setValue(self.draft["offset"])
        self.refresh()

    def audition(self):
        clips = self.comparison()
        left, stop = self.window_range()
        self.stop()
        self.saved_position = self.studio.posn
        self.studio.stop(False)
        self.studio.posn = left
        try:
            self.studio.launch(clips, until=min(stop, max(map(end, clips))), loop=True)
        except (OSError, ValueError, RuntimeError) as exc:
            self.studio.posn = self.saved_position
            self.info.setText(str(exc))
            return
        self.preview_player = self.studio.player

    def stop(self):
        if self.preview_player is not None:
            if self.studio.player is self.preview_player:
                self.studio.stop(False)
                self.studio.seek(self.saved_position)
            self.preview_player = None

    def commit(self):
        item = next((c for c in self.studio.d["clips"] if c["id"] == self.original["id"]), None)
        reference = next((c for c in self.studio.d["clips"] if c["id"] == self.reference["id"]), None)
        if (self.session != self.studio.session or item != self.original
                or reference != self.reference):
            self.info.setText("Selection changed. Reopen Beat Alignment to apply corrections.")
            return
        self.stop()
        fields = ("bpm", "start", "speed", "lock", "sync", "offset", "pitch")
        self.studio.edit(lambda: item.update({key: self.draft[key] for key in fields}))
        self.accept()

    def done(self, result):
        self.stop()
        super().done(result)
