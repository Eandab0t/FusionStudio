"""Offline drum patterns. Each step has an integer musical position."""
import copy
import os
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PyQt5.QtCore import QMimeData, Qt
from PyQt5.QtGui import QColor, QDrag, QPainter, QPixmap
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QHeaderView, QInputDialog,
    QLabel, QListWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QMessageBox,
)

from engine import FF, SAFE, analyze, clip, uid

RATE = 44100
PRESETS = {
    "Breakbeat": ((0, 6, 10), (4, 12, 15), (2, 6, 10, 14)),
    "House": ((0, 4, 8, 12), (4, 12), (2, 6, 10, 14)),
    "Half-time": ((0, 7), (8,), (2, 4, 6, 10, 12, 14)),
}


def new_pattern(bpm):
    return dict(version=1, id=uid(), name="New beat", bpm=round(bpm), bars=1,
                swing=0, lanes=[dict(name=n, voice=n) for n in ("Kick", "Snare", "Hat")],
                hits={})


def chop(media, count, transient):
    length = min(30, media["duration"])
    if length < count * 0.04:
        raise ValueError("This sample is too short for that many slices.")
    edges = np.linspace(0, length, count + 1).tolist()
    if transient:
        peaks = np.asarray(media["peaks"][:int(length * 25)])
        rises = np.diff(peaks, prepend=0)
        for i in range(1, count):
            radius = length / count / 3
            low = max(1, round((edges[i] - radius) * 25))
            high = min(len(rises), round((edges[i] + radius) * 25) + 1)
            if low < high and rises[low:high].max() > 0.025:
                edges[i] = (low + rises[low:high].argmax()) / 25
    return [dict(name=f"Slice {i + 1}", path=media["path"], start=float(a),
                 duration=min(4.0, float(b - a)))
            for i, (a, b) in enumerate(zip(edges, edges[1:]))]


def sample(lane):
    if "path" in lane:
        path = Path(lane["path"])
        if not path.is_absolute() or not path.is_file():
            raise ValueError(f"Missing sample: {path}. Select its row and replace the sample.")
        start = float(lane["start"])
        duration = float(lane["duration"])
        if not 0 <= start <= 86400 or not 0 < duration <= 4:
            raise ValueError("Invalid sample boundaries.")
        raw = subprocess.check_output(
            FF + SAFE + ["-ss", str(start), "-i", str(path), "-t", str(duration),
                         "-map", "0:a:0", "-ac", "2", "-ar", str(RATE), "-f", "f32le", "-"],
            timeout=30,
        )
        pcm = np.frombuffer(raw, "<f4").reshape(-1, 2)
        if not len(pcm):
            raise ValueError(f"No audible samples in {path.name} at that position.")
        return pcm
    t = np.arange(round(RATE * 0.25)) / RATE
    noise = np.random.default_rng(12).uniform(-1, 1, len(t))
    voices = {
        "Kick": lambda: 0.7 * np.sin(2*np.pi * (45*t + 2*(1-np.exp(-38*t)))) * np.exp(-18*t),
        "Snare": lambda: (0.43*noise + 0.18*np.sin(2*np.pi*175*t)) * np.exp(-25*t),
        "Hat": lambda: 0.22*np.diff(noise, prepend=0) * np.exp(-60*t),
    }
    pcm = voices[lane["voice"]]()
    return np.repeat(pcm[:, None], 2, axis=1)


def render(pattern, destination, cancel=None):
    bpm, bars, swing = pattern["bpm"], pattern["bars"], pattern["swing"]
    lanes = pattern["lanes"]
    if (pattern["version"] != 1 or not 30 <= bpm <= 300 or not 1 <= bars <= 8
            or not 0 <= swing <= 0.5 or not 1 <= len(lanes) <= 16):
        raise ValueError("Unsupported beat pattern.")
    step_frames = RATE * 15 / bpm
    frame_count = round(step_frames * bars * 16)
    mix = np.zeros((frame_count, 2), dtype=np.float32)
    decoded = {}
    for key, hit in pattern["hits"].items():
        if cancel is not None and cancel.is_set():
            raise ValueError("Rendering cancelled.")
        lane, step = map(int, key.split(":"))
        if not 0 <= lane < len(lanes) or not 0 <= step < bars * 16:
            raise ValueError("Hit outside pattern.")
        if lane not in decoded:
            decoded[lane] = sample(lanes[lane])
        pcm = decoded[lane]
        pitch, velocity = float(hit.get("pitch", 0)), float(hit.get("velocity", 1))
        if not -12 <= pitch <= 12 or not 0 <= velocity <= 1:
            raise ValueError("Invalid hit settings.")
        if pitch:
            position = np.arange(0, len(pcm), 2**(pitch / 12))
            pcm = np.column_stack([np.interp(position, np.arange(len(pcm)), ch) for ch in pcm.T])
        if hit.get("reverse"):
            pcm = pcm[::-1]
        start = round(step_frames * (step + (swing if step % 2 else 0)))
        pcm = pcm[:frame_count] * velocity
        # Wrap sample tails into the next loop and avoid a hard edge on truncated slices.
        fade = min(len(pcm) // 2, 64)
        if fade:
            ramp = np.linspace(0, 1, fade)
            pcm[:fade] *= ramp[:, None]
            pcm[-fade:] *= ramp[::-1, None]
        end = min(frame_count, start + len(pcm))
        mix[start:end] += pcm[:end-start]
        mix[:len(pcm)-(end-start)] += pcm[end-start:]
    peak = float(np.max(np.abs(mix)))
    if peak > .96:
        mix *= .96 / peak
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(suffix=".wav", dir=destination.parent)
    os.close(fd)
    try:
        with wave.open(temporary, "wb") as out:
            out.setparams((2, 2, RATE, 0, "NONE", ""))
            out.writeframes((mix * 32767).astype("<i2").tobytes())
        # Never overwrite recordings or an existing export.
        os.link(temporary, destination)
    finally:
        os.unlink(temporary)
    return frame_count


BRICKS = {"Single": (0,), "Double": (0, 2), "Roll": (0, 1, 2, 3),
          "Offbeats": (1, 3), "Silence": ()}
BRICK_MIME = "application/x-fusion-rhythm-brick"


class BrickList(QListWidget):
    def startDrag(self, _):
        mime = QMimeData()
        mime.setData(BRICK_MIME, self.currentItem().text().encode())
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec_(Qt.CopyAction)


class Steps(QTableWidget):
    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and self.currentIndex().isValid():
            self.window().toggle_hit(self.currentRow(), self.currentColumn())
            return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(BRICK_MIME):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if self.indexAt(event.pos()).isValid() and event.mimeData().hasFormat(BRICK_MIME):
            event.acceptProposedAction()

    def dropEvent(self, event):
        index = self.indexAt(event.pos())
        brick = bytes(event.mimeData().data(BRICK_MIME)).decode(errors="replace")
        if index.isValid() and brick in BRICKS:
            self.window().place_brick(index.row(), index.column(), brick)
            event.acceptProposedAction()


class BeatLab(QDialog):
    def __init__(self, studio, pattern, button, row, spin):
        super().__init__(studio)
        self.setWindowModality(Qt.WindowModal)
        self.pending = False
        self.studio = studio
        self.insert_at = studio.posn
        self.pattern = copy.deepcopy(pattern)
        self.saved = copy.deepcopy(pattern)
        self.history = []
        self.future = []
        self.setWindowTitle("Fusion Beat Lab")
        self.resize(980, 570)
        layout = QVBoxLayout(self)
        self.mode = QComboBox()
        self.mode.addItems(["Free Build", "Brick Build"])
        self.brick = BrickList()
        self.brick.addItems(BRICKS)
        self.brick.setCurrentRow(0)
        self.brick.setDragEnabled(True)
        self.brick.setMaximumWidth(115)
        self.brick.hide()
        self.mode.currentIndexChanged.connect(lambda index: self.brick.setVisible(index == 1))
        self.preset = QComboBox()
        self.preset.addItems(PRESETS)
        self.bpm = spin(30, 300, pattern["bpm"], lambda v: self.setting("bpm", int(v)), 0)
        self.bars = spin(1, 8, pattern["bars"], self.resize_pattern, 0)
        self.swing = spin(0, 50, pattern["swing"] * 100, lambda v: self.setting("swing", v / 100), 0)
        layout.addWidget(row(QLabel("Mode"), self.mode, QLabel("BPM"), self.bpm,
                             QLabel("Bars"), self.bars, QLabel("Swing %"), self.swing))
        layout.addWidget(row(self.preset, button("Load preset", self.preset_hits),
                             button("Use project BPM", lambda: self.bpm.setValue(round(studio.d["bpm"]))),
                             button("Add / replace sample…", self.add_sample),
                             button("Chop break…", self.chop_sample)))
        self.table = Steps()
        self.table.setAcceptDrops(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.table.horizontalHeader().setDefaultSectionSize(34)
        self.table.cellClicked.connect(self.toggle_hit)
        layout.addWidget(row(self.brick, self.table), 1)
        self.waveform = QLabel()
        self.waveform.setAccessibleName("Selected slice within the source waveform")
        self.waveform.hide()
        layout.addWidget(self.waveform)
        self.table.currentCellChanged.connect(lambda *_: self.draw_waveform())
        self.note = QLabel("Click a step or press Enter to place a hit. Each column is a sixteenth note.")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        layout.addWidget(row(button("Audition row", self.audition),
                             button("Slice boundaries…", self.boundaries),
                             button("Hit settings…", self.hit_settings),
                             button("Undo", lambda: self.restore(self.history, self.future)),
                             button("Redo", lambda: self.restore(self.future, self.history))))
        self.repeat = QCheckBox("Loop preview")
        layout.addWidget(row(button("Save pattern…", self.save), self.repeat,
                             button("Stop preview", self.stop_preview),
                             button("Preview", lambda: self.output("preview")),
                             button("Export WAV…", lambda: self.output("export")),
                             button("Send to timeline", lambda: self.output("timeline")),
                             button("Close", self.reject)))
        self.redraw()

    def redraw(self):
        position = self.table.currentRow(), self.table.currentColumn()
        for field, value in ((self.bpm, self.pattern["bpm"]), (self.bars, self.pattern["bars"]),
                             (self.swing, self.pattern["swing"] * 100)):
            field.blockSignals(True)
            field.setValue(value)
            field.blockSignals(False)
        self.table.setRowCount(len(self.pattern["lanes"]))
        self.table.setColumnCount(self.pattern["bars"] * 16)
        self.table.setVerticalHeaderLabels([lane["name"] for lane in self.pattern["lanes"]])
        self.table.setHorizontalHeaderLabels(
            [f"{i//4+1}" if i % 4 == 0 else "·" for i in range(self.table.columnCount())]
        )
        for lane in range(self.table.rowCount()):
            for step in range(self.table.columnCount()):
                hit = self.pattern["hits"].get(f"{lane}:{step}")
                item = QTableWidgetItem("●" if hit is not None else "·")
                item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(lane, step, item)
        if position[0] >= 0:
            self.table.setCurrentCell(*position)
        self.draw_waveform()

    def draw_waveform(self):
        i = self.table.currentRow()
        lane = self.pattern["lanes"][i] if 0 <= i < len(self.pattern["lanes"]) else {}
        source = self.pattern.get("waveforms", {}).get(lane.get("path"))
        self.waveform.setVisible(bool(source))
        if not source:
            return
        width, height = 340, 38
        image = QPixmap(width, height)
        image.fill(QColor("#101115"))
        painter = QPainter(image)
        start = round(lane["start"] / source["duration"] * width)
        end = round((lane["start"] + lane["duration"]) / source["duration"] * width)
        painter.fillRect(start, 0, max(1, end - start), height, QColor("#504675"))
        painter.setPen(QColor("#48C3B2"))
        for i, peak in enumerate(source["peaks"]):
            x = round(i * width / len(source["peaks"]))
            amplitude = round(min(1, peak) * (height / 2 - 2))
            painter.drawLine(x, height // 2 - amplitude, x, height // 2 + amplitude)
        painter.end()
        self.waveform.setPixmap(image)

    def remember(self):
        self.history = (self.history + [copy.deepcopy(self.pattern)])[-80:]
        self.future.clear()

    def restore(self, source, target):
        if source:
            target.append(self.pattern)
            self.pattern = source.pop()
            self.redraw()

    def setting(self, key, value):
        if self.pattern[key] != value:
            self.remember()
            self.pattern[key] = value

    def resize_pattern(self, value):
        bars = int(value)
        if bars == self.pattern["bars"]:
            return
        self.setting("bars", bars)
        self.pattern["hits"] = {k: h for k, h in self.pattern["hits"].items()
                                if int(k.split(":")[1]) < bars * 16}
        self.redraw()

    def toggle_hit(self, lane, step):
        if self.mode.currentIndex() == 1:
            self.place_brick(lane, step, self.brick.currentItem().text())
            return
        self.remember()
        hits = self.pattern["hits"]
        key = f"{lane}:{step}"
        if key in hits:
            del hits[key]
        else:
            hits[key] = {}
        self.redraw()

    def place_brick(self, lane, step, brick):
        self.remember()
        hits = self.pattern["hits"]
        for j in range(step, min(step + 4, self.table.columnCount())):
            hits.pop(f"{lane}:{j}", None)
        for offset in BRICKS[brick]:
            if step + offset < self.table.columnCount():
                hits[f"{lane}:{step+offset}"] = {}
        self.redraw()

    def preset_hits(self):
        if any("path" in lane for lane in self.pattern["lanes"]) and QMessageBox.question(
            self, "Load preset", "Replace the current samples and hits with the starter kit?"
        ) != QMessageBox.Yes:
            return
        self.remember()
        self.pattern["lanes"] = new_pattern(self.pattern["bpm"])["lanes"]
        self.pattern.pop("waveforms", None)
        self.pattern["hits"] = {
            f"{lane}:{16*bar+step}": {}
            for lane, steps in enumerate(PRESETS[self.preset.currentText()])
            for bar in range(self.pattern["bars"]) for step in steps
        }
        self.redraw()

    def import_audio(self, slices, replace=None, transient=False):
        path = QFileDialog.getOpenFileName(self, "Choose a sample")[0]
        if not path:
            return
        studio = self.studio
        if studio.busy:
            self.note.setText("Finish the active Fusion Studio job first.")
            return
        def complete(result):
            lanes, waveform = result
            self.remember()
            waves = self.pattern.setdefault("waveforms", {})
            waves[lanes[0]["path"]] = waveform
            if replace is None:
                self.pattern["lanes"].extend(lanes)
            else:
                self.pattern["lanes"][replace] = lanes[0]
            used = {lane.get("path") for lane in self.pattern["lanes"]}
            self.pattern["waveforms"] = {p: w for p, w in waves.items() if p in used}
            self.redraw()
            self.draw_waveform()

        def work():
            media = analyze(path, cancel=studio.cancel)
            peaks = np.asarray(media["peaks"])
            step = max(1, (len(peaks) + 159) // 160)
            overview = np.maximum.reduceat(peaks, np.arange(0, len(peaks), step))
            return chop(media, slices, transient), dict(duration=media["duration"], peaks=overview.tolist())

        self.run_job(work, complete)

    def run_job(self, work, complete):
        studio = self.studio
        self.pending = True
        self.setEnabled(False)

        def reset(_):
            studio.done.disconnect(reset)
            self.pending = False
            self.setEnabled(True)

        studio.done.connect(reset, Qt.QueuedConnection)
        studio.job(work, complete, False)

    def reject(self):
        if self.pending:
            return
        if self.pattern != self.saved and QMessageBox.question(
            self, "Unsaved beat", "Close and discard edits to this pattern?"
        ) != QMessageBox.Yes:
            return
        self.stop_preview()
        super().reject()

    def stop_preview(self):
        if self.studio.beat_preview:
            self.studio.stop()
            self.studio.seek(self.insert_at)

    def add_sample(self):
        current = self.table.currentRow()
        replace = None
        if current >= 0 and QMessageBox.question(
            self, "Replace sample", "Replace the sample in the selected row? Choose No to add a row."
        ) == QMessageBox.Yes:
            replace = current
        if replace is None and len(self.pattern["lanes"]) >= 16:
            self.note.setText("All 16 rows are in use. Select a row to replace.")
        else:
            self.import_audio(1, replace)

    def chop_sample(self):
        remaining = 16 - len(self.pattern["lanes"])
        if remaining < 2:
            self.note.setText("Chopping needs at least two free rows.")
            return
        count, ok = QInputDialog.getInt(self, "Chop break", "Slices", min(8, remaining), 2, remaining)
        if ok:
            method, ok = QInputDialog.getItem(
                self, "Slice method", "Method", ["Transient-assisted", "Equal length"], 0, False
            )
            if ok:
                self.import_audio(count, transient=method == "Transient-assisted")

    def boundaries(self):
        i = self.table.currentRow()
        if i < 0 or "path" not in self.pattern["lanes"][i]:
            self.note.setText("Select an imported sample row first.")
            return
        lane = self.pattern["lanes"][i]
        start, ok = QInputDialog.getDouble(self, "Slice start", "Start in seconds", lane["start"], 0, 86400, 3)
        if not ok:
            return
        length, ok = QInputDialog.getDouble(self, "Slice duration", "Duration in seconds", lane["duration"], .01, 4, 3)
        if ok:
            self.remember()
            lane.update(start=start, duration=length)
            self.draw_waveform()

    def hit_settings(self):
        key = f"{self.table.currentRow()}:{self.table.currentColumn()}"
        hit = self.pattern["hits"].get(key)
        if hit is None:
            self.note.setText("Select a placed hit first.")
            return
        velocity, ok = QInputDialog.getInt(self, "Velocity", "Velocity %", round(hit.get("velocity", 1)*100), 0, 100)
        if not ok:
            return
        pitch, ok = QInputDialog.getInt(self, "Pitch", "Semitones", hit.get("pitch", 0), -12, 12)
        if not ok:
            return
        direction, ok = QInputDialog.getItem(self, "Direction", "Playback", ["Forward", "Reverse"],
                                            int(hit.get("reverse", False)), False)
        if ok:
            self.remember()
            hit.update(velocity=velocity/100, pitch=pitch, reverse=direction == "Reverse")

    def save(self):
        name, ok = QInputDialog.getText(self, "Save beat pattern", "Name", text=self.pattern["name"])
        if ok and name.strip():
            self.pattern["name"] = name.strip()[:100]
            self.store()

    def store(self):
        pattern = copy.deepcopy(self.pattern)
        self.studio.edit(lambda: self.studio.d.setdefault("beat_patterns", {}).update({pattern["id"]: pattern}))
        self.saved = copy.deepcopy(pattern)
        self.note.setText(f"Saved “{pattern['name']}” in the project.")

    def audition(self):
        lane = self.table.currentRow()
        if lane < 0:
            self.note.setText("Select a sample row to audition.")
            return
        pattern = copy.deepcopy(self.pattern)
        pattern.update(bars=2, lanes=[pattern["lanes"][lane]], hits={"0:0": {}})
        self.output("preview", pattern, audition=True)

    def output(self, action, pattern=None, audition=False):
        studio = self.studio
        if studio.busy:
            self.note.setText("Finish the active Fusion Studio job first.")
            return
        if pattern is None:
            pattern = copy.deepcopy(self.pattern)
        if not pattern["hits"]:
            self.note.setText("Place a hit or load a preset first.")
            return
        seconds = pattern["bars"] * 240 / pattern["bpm"]
        repeat = action == "preview" and not audition and self.repeat.isChecked()
        if repeat and seconds > 30:
            self.note.setText("Loop preview supports patterns up to 30 seconds.")
            return
        if action == "export":
            target = QFileDialog.getSaveFileName(self, "Export beat", "", "Wave audio (*.wav)", options=QFileDialog.DontConfirmOverwrite)[0]
            if not target:
                return
            if not target.lower().endswith(".wav"):
                target += ".wav"
        elif action == "timeline":
            target = Path.home() / ".local/share/fusion-studio/beats" / f"{uid()}.wav"
        else:
            # Preview audio is temporary; Playback opens it from the existing graph.
            directory = Path(tempfile.gettempdir()) / f"fusion-beat-{uid()}"
            target = directory / "preview.wav"

        def work():
            frames = render(pattern, target, studio.cancel)
            if action == "timeline":
                try:
                    media = analyze(target, cancel=studio.cancel)
                except Exception:
                    target.unlink(missing_ok=True)
                    raise
                media["duration"] = frames / RATE
                return media
            return dict(path=str(target), duration=frames / RATE,
                        bpm=pattern["bpm"], key="?", offset=0)

        def complete(media):
            if action == "export":
                studio.msg.setText(f"Exported {target}")
                return
            if action == "preview":
                studio.stop()
                studio.loop.setChecked(False)
                studio.beat_preview = Path(target)
                try:
                    studio.launch([clip(media, 0)], until=media["duration"], loop=repeat)
                except Exception:
                    studio.stop()
                    self.note.setText("Could not open audio output.")
                else:
                    self.note.setText("Playing preview. Press Stop to return to editing.")
                return
            studio.media[media["path"]] = media
            used = {item["lane"] for item in studio.d["clips"]}
            lane = next((i for i in range(16) if i not in used), 15)
            self.stop_preview()
            timeline_clip = clip(media, lane, self.insert_at)
            timeline_clip.update(bpm=pattern["bpm"], offset=0, beat_pattern=pattern["id"])
            studio.sel = {timeline_clip["id"]}

            def insert():
                studio.d.setdefault("beat_patterns", {})[pattern["id"]] = pattern
                studio.d["files"].append(media["path"])
                studio.d["clips"].append(timeline_clip)

            studio.edit(insert)
            self.saved = copy.deepcopy(self.pattern)
            self.accept()

        self.run_job(work, complete)
