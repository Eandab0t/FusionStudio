"""Compare the production beat grids against cached source waveforms."""
import copy
import math
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QPainter
from PyQt5.QtWidgets import (
    QCheckBox, QDialog, QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from engine import (
    align, anchor, beat_at, end, legacy_beat_map, source_at_beat, sync,
    validate_beat_map,
)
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
            points = item.get("beat_map") or legacy_beat_map(
                media.get("duration", item["src"] + item["length"]),
                item.get("bpm", 0), item.get("offset", 0),
            )
            if points:
                first_source = item["src"] + (max(left, item["start"]) - item["start"]) * item["speed"]
                last_source = item["src"] + (min(stop, end(item)) - item["start"]) * item["speed"]
                first_beat = math.floor(beat_at(points, first_source))
                last_beat = math.ceil(beat_at(points, last_source))
                for beat in range(first_beat, min(last_beat + 1, first_beat + 2048)):
                    source = source_at_beat(points, beat)
                    timeline = item["start"] + (source - item["src"]) / item["speed"]
                    if left <= timeline <= stop:
                        x = round(10 + (timeline - left) * scale)
                        p.setPen(QColor(TOKENS["amber"] if beat % 4 == 0 else TOKENS["border"]))
                        p.drawLine(x, center - 34, x, center + 34)


class Alignment(QDialog):
    def __init__(self, studio, reference, incoming, proposal=None):
        super().__init__(studio)
        self.studio, self.session = studio, studio.session
        self.reference = copy.deepcopy(reference)
        self.original = copy.deepcopy(incoming)
        self.draft = copy.deepcopy(incoming)
        if proposal:
            self.draft.update(proposal)
        initial_map = self.draft.get("beat_map") or legacy_beat_map(
            studio.media.get(self.draft["path"], {}).get(
                "duration", self.draft["src"] + self.draft["length"]
            ),
            self.draft.get("bpm", 0), self.draft.get("offset", 0),
        )
        if len(initial_map) >= 2:
            self.draft["beat_map"] = validate_beat_map(initial_map)
        else:
            self.draft.pop("beat_map", None)
        self.map_manual = False
        self.preview_player = None
        self.setWindowTitle("Beat Alignment")
        self.resize(900, 575)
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
        self.map_table = QTableWidget(0, 3)
        self.map_table.setHorizontalHeaderLabels(["Source time (s)", "Musical beat", "Confidence"])
        self.map_table.setMaximumHeight(112)
        self.map_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.map_table)
        self.fill_map_table()
        map_actions = QHBoxLayout()
        for label, action in (
            ("Update grid", self.update_beat_map),
            ("Add anchor at view center", self.add_map_anchor),
            ("Mark selected as downbeat", self.mark_downbeat),
            ("Remove selected anchor", self.remove_map_anchor),
        ):
            control = QPushButton(label)
            control.clicked.connect(action)
            map_actions.addWidget(control)
        layout.addLayout(map_actions)
        map_note = QLabel(
            "Beat maps are saved with the clip and drawn on both waveforms. "
            "Playback/export still use constant-tempo stretching."
        )
        map_note.setWordWrap(True)
        layout.addWidget(map_note)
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
        offsets = self.map_offsets(a, b)
        self.info.setText(
            ("Beat-map offsets at shared beats: " + ", ".join(offsets)
             if offsets else "No shared beat-map points in the visible overlap.")
            + "  Grid display only; variable-tempo rendering is not enabled."
        )
        self.waveform.update()

    def map_offsets(self, reference, incoming):
        ref_map = reference.get("beat_map") or legacy_beat_map(
            self.studio.media.get(reference["path"], {}).get(
                "duration", reference["src"] + reference["length"]
            ), reference.get("bpm", 0), reference.get("offset", 0),
        )
        in_map = incoming.get("beat_map") or legacy_beat_map(
            self.studio.media.get(incoming["path"], {}).get(
                "duration", incoming["src"] + incoming["length"]
            ), incoming.get("bpm", 0), incoming.get("offset", 0),
        )
        if not ref_map or not in_map:
            return []
        lo, hi = max(reference["start"], incoming["start"]), min(end(reference), end(incoming))
        if hi <= lo:
            return []
        source = reference["src"] + (lo-reference["start"]) * reference["speed"]
        first = math.ceil(beat_at(ref_map, source))
        result = []
        for beat in range(first, first + 12):
            ref_source = source_at_beat(ref_map, beat)
            ref_time = reference["start"] + (ref_source-reference["src"]) / reference["speed"]
            if not lo <= ref_time < hi:
                continue
            incoming_source = incoming["src"] + (ref_time-incoming["start"]) * incoming["speed"]
            nearest = round(beat_at(in_map, incoming_source))
            other_source = source_at_beat(in_map, nearest)
            other_time = incoming["start"] + (other_source-incoming["src"]) / incoming["speed"]
            result.append(f"{(other_time-ref_time)*1000:+.0f} ms")
            if len(result) == 3:
                break
        return result

    def fill_map_table(self):
        points = self.draft.get("beat_map", [])
        self.map_table.setRowCount(len(points))
        for row, point in enumerate(points):
            for col, value in enumerate((point["source_time"], point["beat"], point["confidence"])):
                cell = QTableWidgetItem(f"{value:.4f}" if col < 2 else f"{value:.2f}")
                if col == 2:
                    cell.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                self.map_table.setItem(row, col, cell)

    def read_map_table(self):
        if self.map_table.rowCount() == 0:
            self.draft.pop("beat_map", None)
            return True
        try:
            points = validate_beat_map([
                {
                    "source_time": float(self.map_table.item(row, 0).text()),
                    "beat": float(self.map_table.item(row, 1).text()),
                    "confidence": self.draft["beat_map"][row].get("confidence", 0),
                }
                for row in range(self.map_table.rowCount())
            ])
        except (ValueError, AttributeError, IndexError) as exc:
            self.info.setText(f"Beat map not applied: {exc}")
            return False
        self.draft["beat_map"] = points
        self.map_manual = True
        return True

    def update_beat_map(self):
        if self.read_map_table():
            self.refresh()

    def add_map_anchor(self):
        if not self.read_map_table():
            return
        if len(self.draft.get("beat_map", ())) < 2:
            self.info.setText("Set source BPM and first beat first to create a starting grid.")
            return
        source = self.draft["src"] + (self.center.value()-self.draft["start"]) * self.draft["speed"]
        source_duration = self.studio.media.get(self.draft["path"], {}).get(
            "duration", self.draft["src"] + self.draft["length"]
        )
        source = max(0, min(source_duration, source))
        beat = round(beat_at(self.draft["beat_map"], source))
        if any(abs(point["beat"]-beat) < 1e-6 for point in self.draft["beat_map"]):
            self.info.setText("That musical beat already has an anchor. Edit its row instead.")
            return
        self.draft["beat_map"].append({"source_time": source, "beat": beat, "confidence": 1.0})
        self.draft["beat_map"].sort(key=lambda point: point["source_time"])
        try:
            self.draft["beat_map"] = validate_beat_map(self.draft["beat_map"])
        except ValueError as exc:
            self.draft["beat_map"].pop()
            self.info.setText(f"Anchor not added: {exc}")
            return
        self.fill_map_table()
        self.map_manual = True
        self.map_table.selectRow(next(
            row for row, point in enumerate(self.draft["beat_map"]) if point["source_time"] == source
        ))
        self.refresh()

    def mark_downbeat(self):
        if not self.read_map_table():
            return
        row = self.map_table.currentRow()
        if row < 0:
            self.info.setText("Select a beat-map anchor first.")
            return
        correction = self.draft["beat_map"][row]["beat"]
        for point in self.draft["beat_map"]:
            point["beat"] -= correction
        self.draft["beat_map"] = validate_beat_map(self.draft["beat_map"])
        self.fill_map_table()
        self.map_manual = True
        self.draft["offset"] = self.draft["beat_map"][row]["source_time"]
        self.first_beat.setValue(self.draft["offset"])
        self.map_table.selectRow(row)
        self.refresh()

    def remove_map_anchor(self):
        if not self.read_map_table():
            return
        row = self.map_table.currentRow()
        if row < 0 or self.map_table.rowCount() <= 2:
            self.info.setText("Select an anchor; a beat map must retain at least two.")
            return
        del self.draft["beat_map"][row]
        self.fill_map_table()
        self.map_manual = True
        self.refresh()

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
        if not self.map_manual:
            points = legacy_beat_map(
                self.studio.media.get(self.draft["path"], {}).get(
                    "duration", self.draft["src"] + self.draft["length"]
                ), self.draft.get("bpm", 0), position,
            )
            if len(points) >= 2:
                self.draft["beat_map"] = points
                self.fill_map_table()
            else:
                self.draft.pop("beat_map", None)
        self.refresh()

    def shift(self):
        self.draft["start"] = max(0, min(86400, self.draft["start"] + self.nudge.value()/1000))
        self.refresh()

    def reset(self):
        self.draft = copy.deepcopy(self.original)
        points = self.draft.get("beat_map") or legacy_beat_map(
            self.studio.media.get(self.draft["path"], {}).get(
                "duration", self.draft["src"] + self.draft["length"]
            ), self.draft.get("bpm", 0), self.draft.get("offset", 0),
        )
        if len(points) >= 2:
            self.draft["beat_map"] = validate_beat_map(points)
        else:
            self.draft.pop("beat_map", None)
        self.map_manual = False
        self.fill_map_table()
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
        if not self.read_map_table():
            return
        item = next((c for c in self.studio.d["clips"] if c["id"] == self.original["id"]), None)
        reference = next((c for c in self.studio.d["clips"] if c["id"] == self.reference["id"]), None)
        if (self.session != self.studio.session or item != self.original
                or reference != self.reference):
            self.info.setText("Selection changed. Reopen Beat Alignment to apply corrections.")
            return
        self.stop()
        fields = ("bpm", "start", "speed", "lock", "sync", "offset", "pitch")
        if self.draft.get("beat_map"):
            fields += ("beat_map",)
        self.studio.edit(lambda: item.update({key: self.draft[key] for key in fields}))
        self.accept()

    def done(self, result):
        self.stop()
        super().done(result)
