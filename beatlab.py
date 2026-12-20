"""Offline compositions on a shared integer sixteenth-note grid."""
import copy
import os
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PyQt5.QtCore import QMimeData, QTimer, Qt
from PyQt5.QtGui import QColor, QDrag, QKeySequence, QPainter, QPixmap
from PyQt5.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QHeaderView, QInputDialog,
    QLabel, QListWidget, QListWidgetItem, QLineEdit, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QMessageBox,
)

from engine import FF, SAFE, analyze, clip, uid
from sampler import PAD_MIME, Sampler, pad_pcm, read_pad_samples
from song_arrangement import (MAX_SONG_BARS, MAX_TRACKS, add_block,
                              ensure_arrangement, expand_arrangement, take_sources,
                              validate_arrangement)

RATE = 44100
PRESETS = {
    "Breakbeat": ((0, 6, 10), (4, 12, 15), (2, 6, 10, 14)),
    "House": ((0, 4, 8, 12), (4, 12), (2, 6, 10, 14)),
    "Half-time": ((0, 7), (8,), (2, 4, 6, 10, 12, 14)),
}


NOTES = "C C♯ D E♭ E F F♯ G A♭ A B♭ B".split()
SCALES = {
    "Major": (0, 2, 4, 5, 7, 9, 11), "Natural minor": (0, 2, 3, 5, 7, 8, 10),
    "Harmonic minor": (0, 2, 3, 5, 7, 8, 11), "Melodic minor": (0, 2, 3, 5, 7, 9, 11),
    "Major pentatonic": (0, 2, 4, 7, 9), "Minor pentatonic": (0, 3, 5, 7, 10),
    "Blues": (0, 3, 5, 6, 7, 10), "Dorian": (0, 2, 3, 5, 7, 9, 10),
    "Phrygian": (0, 1, 3, 5, 7, 8, 10), "Mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "Chromatic": tuple(range(12)),
}
METERS = {"4/4": (4, 4), "3/4": (3, 4), "6/8": (6, 2)}
KIT = {"Kick": "Drums", "Snare": "Drums", "Hat": "Drums", "Clap": "Drums",
       "Piano": "Keys", "Bass": "Bass", "Pluck": "Synth", "Bell": "Keys"}
PITCHED = {"Piano", "Bass", "Pluck", "Bell"}


def meter(pattern):
    return METERS[pattern.get("meter", "4/4")]


def steps_per_bar(pattern):
    beats, subdivision = meter(pattern)
    return beats * subdivision


def note_name(note):
    return f"{NOTES[note % 12]}{note // 12 - 1}"


def pitched_tone(voice, note, frames):
    t = np.arange(frames) / RATE
    phase = 2 * np.pi * (440 * 2 ** ((note - 69) / 12)) * t
    if voice == "Bass":
        return .25 * (np.sin(phase) + .22 * np.sin(2 * phase))
    if voice == "Bell":
        return .18 * (np.sin(phase) + .38 * np.sin(2.41 * phase) * np.exp(-7 * t))
    if voice == "Pluck":
        return .26 * (np.sin(phase) + .45 * np.sin(3 * phase) * np.exp(-14 * t)) * np.exp(-4 * t)
    return .22 * (np.sin(phase) + .28 * np.sin(2 * phase) * np.exp(-5 * t)) * np.exp(-1.8 * t)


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
        "Clap": lambda: .35 * noise * (np.exp(-40*t) + .5 * np.exp(-90*abs(t-.022))),
        "Hat": lambda: 0.22*np.diff(noise, prepend=0) * np.exp(-60*t),
    }
    pcm = voices[lane["voice"]]()
    return np.repeat(pcm[:, None], 2, axis=1)


def render(pattern, destination, cancel=None, metronome=False):
    bpm, bars, swing = pattern["bpm"], pattern["bars"], pattern["swing"]
    lanes = pattern["lanes"]
    if (pattern["version"] != 1 or not 30 <= bpm <= 300 or not 1 <= bars <= MAX_SONG_BARS
            or not 0 <= swing <= 0.5 or not 1 <= len(lanes) <= 48):
        raise ValueError("Unsupported beat pattern.")
    if not isinstance(pattern.get("hits"), dict) or len(pattern["hits"]) > 16384:
        raise ValueError("Beat pattern contains too many events to render safely.")
    step_frames = RATE * 15 / bpm
    total_steps = bars * steps_per_bar(pattern)
    frame_count = round(step_frames * total_steps)
    mix = np.zeros((frame_count, 2), dtype=np.float32)
    decoded = {}
    def event_step(item):
        _, step = map(int, item[0].split(":"))
        return max(0, step + item[1].get("offset", 0) + (swing if step % 2 else 0))

    events = sorted(pattern["hits"].items(), key=event_step)
    used = {int(key.split(":")[0]) for key, _ in events}
    if any(not 0 <= lane < len(lanes) for lane in used):
        raise ValueError("Hit outside pattern.")
    pad_sources = read_pad_samples({i: lanes[i] for i in used if "pad_id" in lanes[i]})
    choke_starts = [
        (index, round(step_frames * event_step(item)))
        for index, item in enumerate(events)
        if lanes[int(item[0].split(":")[0])].get("choke") and not item[1].get("mute")
    ]
    choke_limits = {
        index: (choke_starts[(i+1) % len(choke_starts)][1] + (frame_count if i+1 == len(choke_starts) else 0)) - start
        for i, (index, start) in enumerate(choke_starts)
    }
    for event_index, (key, hit) in enumerate(events):
        if cancel is not None and cancel.is_set():
            raise ValueError("Rendering cancelled.")
        lane, step = map(int, key.split(":"))
        if not 0 <= lane < len(lanes) or not 0 <= step < total_steps:
            raise ValueError("Hit outside pattern.")
        instrument = lanes[lane]
        if hit.get("mute"):
            continue
        pitch, velocity = float(hit.get("pitch", 0)), float(hit.get("velocity", 1))
        pan = float(hit.get("pan", 0))
        if not -12 <= pitch <= 12 or not 0 <= velocity <= 1 or not -1 <= pan <= 1:
            raise ValueError("Invalid hit settings.")
        voice = instrument.get("voice")
        if voice in PITCHED:
            notes = hit.get("notes", [36 if voice == "Bass" else 60])
            length = int(hit.get("steps", 4))
            if not 1 <= length <= 64 or not 1 <= len(notes) <= 8 or any(
                not isinstance(n, int) or not 0 <= n <= 127 for n in notes
            ):
                raise ValueError("Invalid instrument note.")
            frames = min(frame_count, round(step_frames * length))
            mono = sum(pitched_tone(voice, n + pitch, frames) for n in notes) / len(notes)**.5
            pcm = np.repeat(mono[:, None], 2, axis=1)
            if "pad_id" in instrument:
                pcm = pad_pcm(instrument, bpm, pcm)
        else:
            if lane not in decoded:
                raw = pad_sources[lane] if lane in pad_sources else sample(instrument)
                decoded[lane] = pad_pcm(instrument, bpm, raw) if "pad_id" in instrument else raw
            pcm = decoded[lane]
            if pitch:
                position = np.arange(0, len(pcm), 2**(pitch / 12))
                pcm = np.column_stack([np.interp(position, np.arange(len(pcm)), ch) for ch in pcm.T])
        if hit.get("reverse"):
            pcm = pcm[::-1]
        start = min(frame_count-1, round(step_frames * event_step((key, hit))))
        if "pad_id" in instrument:
            requested = round(step_frames * hit.get("steps", 0))
            if requested > 0:
                if instrument.get("loop") and len(pcm) and requested > len(pcm):
                    pcm = np.tile(pcm, (min(256, (requested+len(pcm)-1)//len(pcm)), 1))
                pcm = pcm[:requested]
            if event_index in choke_limits:
                pcm = pcm[:choke_limits[event_index]]
        pcm = pcm[:frame_count] * velocity * [min(1, 1-pan), min(1, 1+pan)]
        # Wrap sample tails into the next loop and avoid a hard edge on truncated slices.
        fade = min(len(pcm) // 2, 64)
        if fade:
            ramp = np.linspace(0, 1, fade)
            pcm[:fade] *= ramp[:, None]
            pcm[-fade:] *= ramp[::-1, None]
        end = min(frame_count, start + len(pcm))
        mix[start:end] += pcm[:end-start]
        mix[:len(pcm)-(end-start)] += pcm[end-start:]
    if metronome:
        _, division = meter(pattern)
        tick_time = np.arange(round(RATE * .025)) / RATE
        for step in range(0, total_steps, division):
            start = round(step * step_frames)
            hz = 1250 if step % steps_per_bar(pattern) == 0 else 850
            tick = .13 * np.sin(2*np.pi*hz*tick_time) * np.exp(-170*tick_time)
            end = min(frame_count, start+len(tick))
            mix[start:end] += tick[:end-start, None]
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
SOUND_MIME = "application/x-fusion-sound"
TAKE_MIME = "application/x-fusion-take"
HIT_MIME = "application/x-fusion-hit"
BLOCK_MIME = "application/x-fusion-song-block"


class DragList(QListWidget):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.setDragEnabled(True)

    def startDrag(self, _):
        item = self.currentItem()
        if item is None:
            return
        mime = QMimeData()
        mime.setData(self.kind, (item.data(Qt.UserRole) or item.text()).encode())
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec_(Qt.CopyAction)


class Steps(QTableWidget):
    def __init__(self, lab):
        super().__init__(lab)
        self.lab = lab

    def keyPressEvent(self, event):
        lab = self.lab
        if event.matches(QKeySequence.Undo):
            lab.restore(lab.history, lab.future)
            return
        if event.matches(QKeySequence.Redo):
            lab.restore(lab.future, lab.history)
            return
        if event.matches(QKeySequence.Copy):
            if lab.mode.currentIndex() == 4:
                lab.copy_song_block()
                return
            lab.copy_blocks()
            return
        if event.matches(QKeySequence.Paste):
            if lab.mode.currentIndex() == 4:
                lab.paste_song_block()
                return
            lab.paste_blocks()
            return
        if event.modifiers() == Qt.AltModifier and event.key() in (Qt.Key_Left, Qt.Key_Right):
            if lab.mode.currentIndex() == 4:
                block = lab.selected_song_block()
                if block:
                    lab.move_song_block(block["id"], block["track"],
                                        block["start_bar"] + (-1 if event.key() == Qt.Key_Left else 1))
                return
            lab.move_blocks(-1 if event.key() == Qt.Key_Left else 1)
            return
        if event.key() == Qt.Key_Delete:
            lab.delete_blocks()
            return
        if event.key() == Qt.Key_D and event.modifiers() == Qt.ControlModifier:
            if lab.mode.currentIndex() == 4:
                lab.duplicate_song_block()
                return
            lab.copy_blocks()
            lab.paste_blocks(offset=True)
            return
        if lab.mode.currentIndex() == 4 and event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            if event.key() == Qt.Key_Space:
                lab.play_pause()
            else:
                lab.output("preview")
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and self.currentIndex().isValid():
            self.lab.toggle_hit(self.currentRow(), self.currentColumn())
            return
        super().keyPressEvent(event)

    def startDrag(self, actions):
        entry = self.currentIndex()
        if self.lab.mode.currentIndex() != 4 or not entry.isValid():
            return
        block = self.lab.selected_song_block()
        if block is not None:
            mime = QMimeData()
            mime.setData(BLOCK_MIME, block["id"].encode())
            drag = QDrag(self)
            drag.setMimeData(mime)
            drag.exec_(Qt.MoveAction)
            return
        location = f"{entry.row()}:{entry.column()}"
        if location not in self.lab.pattern["hits"]:
            return
        mime = QMimeData()
        mime.setData(HIT_MIME, location.encode())
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec_(Qt.MoveAction)

    def dragEnterEvent(self, event):
        if any(event.mimeData().hasFormat(kind) for kind in
               (BRICK_MIME, SOUND_MIME, PAD_MIME, TAKE_MIME, HIT_MIME, BLOCK_MIME)):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if self.indexAt(event.pos()).isValid():
            self.dragEnterEvent(event)

    def dropEvent(self, event):
        index = self.indexAt(event.pos())
        lab = self.lab
        if not index.isValid():
            return
        column = index.column()
        if lab.mode.currentIndex() == 4:
            column = lab.arrangement_bar(column)
            take = bytes(event.mimeData().data(TAKE_MIME)).decode(errors="replace")
            if take and event.source() is lab.takes:
                if lab.arrange_take(take, column, index.row()):
                    event.acceptProposedAction()
                return
            block_id = bytes(event.mimeData().data(BLOCK_MIME)).decode(errors="replace")
            if block_id and event.source() is self:
                if lab.move_song_block(block_id, index.row(), column):
                    event.acceptProposedAction()
                return
            if event.source() is self and event.mimeData().hasFormat(HIT_MIME):
                old = bytes(event.mimeData().data(HIT_MIME)).decode(errors="replace")
                lane = old.partition(":")[0]
                target = f"{lane}:{column}"
                hits = lab.pattern["hits"]
                if old in hits and target not in hits:
                    lab.remember()
                    hits[target] = hits.pop(old)
                    lab.redraw()
                    event.acceptProposedAction()
                return
        pad = bytes(event.mimeData().data(PAD_MIME)).decode(errors="replace")
        if index.isValid() and pad.isdecimal() and 0 <= int(pad) < 16 and lab.mode.currentIndex() != 2:
            lab.sampler.place(int(pad), column)
            event.acceptProposedAction()
            return
        sound = bytes(event.mimeData().data(SOUND_MIME)).decode(errors="replace")
        if index.isValid() and sound in KIT and lab.mode.currentIndex() != 2:
            lab.place_sound(sound, column)
            event.acceptProposedAction()
            return
        brick = bytes(event.mimeData().data(BRICK_MIME)).decode(errors="replace")
        if index.isValid() and brick in BRICKS and self.lab.mode.currentIndex() == 1:
            self.lab.place_brick(index.row(), index.column(), brick)
            event.acceptProposedAction()


class BeatLab(QDialog):
    def __init__(self, studio, pattern, button, row, spin):
        super().__init__(studio)
        self.setWindowModality(Qt.WindowModal)
        self.pending = False
        self.paused = False
        self.copied = []
        self.copied_song_block = None
        self.jam_snapshot = None
        self.studio = studio
        self.insert_at = studio.posn
        self.pattern = copy.deepcopy(pattern)
        self.saved = copy.deepcopy(pattern)
        self.history = []
        self.future = []
        self.setWindowTitle("Fusion Beat Lab")
        self.resize(1160, 825)
        layout = QVBoxLayout(self)
        self.mode = QComboBox()
        self.mode.addItems(["Blocks", "Rhythm bricks", "Piano roll", "Samples / Free Build", "Arrangement"])
        self.brick = DragList(BRICK_MIME)
        self.brick.addItems(BRICKS)
        self.brick.setCurrentRow(0)
        self.brick.setDragEnabled(True)
        self.brick.setMaximumWidth(115)
        self.brick.hide()
        self.mode.currentIndexChanged.connect(lambda index: self.brick.setVisible(index == 1))
        self.preset = QComboBox()
        self.preset.addItems(PRESETS)
        self.bpm = spin(30, 300, pattern["bpm"], lambda v: self.setting("bpm", int(v)), 0)
        self.bars = spin(1, 16, pattern["bars"], self.resize_pattern, 0)
        self.swing = spin(0, 50, pattern["swing"] * 100, lambda v: self.setting("swing", v / 100), 0)
        self.key = QComboBox()
        self.key.addItems(NOTES)
        self.scale = QComboBox()
        self.scale.addItems(SCALES)
        self.signature = QComboBox()
        self.signature.addItems(METERS)
        self.lock_scale = QCheckBox("Scale lock")
        self.lane_picker = QComboBox()
        self.octave = spin(1, 7, 3, lambda _: self.redraw(), 0)
        self.lane_picker.currentIndexChanged.connect(self.choose_instrument)
        self.key.currentIndexChanged.connect(lambda value: self.musical_setting("key", value))
        self.scale.currentTextChanged.connect(lambda value: self.musical_setting("scale", value))
        self.signature.currentTextChanged.connect(self.change_meter)
        self.lock_scale.toggled.connect(lambda value: self.musical_setting("scale_lock", value))
        self.mode.currentIndexChanged.connect(self.change_view)
        self.taps = []
        self.repeat = QCheckBox("Loop")
        self.metronome = QCheckBox("Click")
        self.metronome.setToolTip("Metronome during preview")
        self.sampler = Sampler(self, button, row, spin)
        self.show_pads = QCheckBox("Sampler")
        self.show_pads.setChecked(True)
        pad_scroll = QScrollArea()
        pad_scroll.setWidgetResizable(True)
        pad_scroll.setMinimumHeight(275)
        pad_scroll.setMaximumHeight(425)
        pad_scroll.setWidget(self.sampler)
        self.show_pads.toggled.connect(pad_scroll.setVisible)
        layout.addWidget(row(self.show_pads, button("Test / Jam", self.jam),
                             button("Play / pause", self.play_pause),
                             button("Stop", self.stop_preview),
                             button("Project BPM", lambda: self.bpm.setValue(round(studio.d["bpm"])))))
        layout.addWidget(pad_scroll)
        QApplication.instance().installEventFilter(self)
        layout.addWidget(row(QLabel("View"), self.mode, QLabel("Key"), self.key, self.scale,
                             self.lock_scale, QLabel("Meter"), self.signature))
        self.piano_tools = row(QLabel("Instrument"), self.lane_picker, QLabel("Lowest octave"),
                               self.octave, button("Add chord…", self.chord), button("Add progression…", self.progression))
        layout.addWidget(self.piano_tools)
        self.sample_tools = row(self.preset, button("Load drums", self.preset_hits),
                                button("Import sample…", self.add_sample),
                                button("Chop break…", self.chop_sample))
        layout.addWidget(self.sample_tools)
        self.library = DragList(SOUND_MIME)
        self.library.setAccessibleName("Sound library")
        for voice, category in KIT.items():
            item = QListWidgetItem(f"{category} · {voice}")
            item.setData(Qt.UserRole, voice)
            self.library.addItem(item)
        self.library.setCurrentRow(0)
        self.library.itemDoubleClicked.connect(lambda _: self.add_voice())
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search sounds")
        self.search.textChanged.connect(self.filter_library)
        self.table = Steps(self)
        self.table.setAcceptDrops(True)
        self.takes = DragList(TAKE_MIME)
        self.takes.addItems(list("ABCDEF"))
        self.takes.setDragEnabled(True)
        self.takes.setMaximumWidth(64)
        self.takes.setAccessibleName("Drag pattern takes to the arrangement")
        self.takes.hide()
        self.arrange_snap = QComboBox()
        self.arrange_snap.addItems(["Bar", "2 bars", "4 bars"])
        self.arrange_snap.setCurrentText("Bar")
        self.song_bars = spin(1, MAX_SONG_BARS, 16, self.set_song_bars, 0)
        self.loop_start = spin(1, MAX_SONG_BARS, 1, lambda v: self.set_song_loop(start=v-1), 0)
        self.loop_end = spin(1, MAX_SONG_BARS, 16, lambda v: self.set_song_loop(end=v), 0)
        self.arrange_options = row(QLabel("Song snap"), self.arrange_snap,
                                   QLabel("Bars"), self.song_bars,
                                   button("+ Track", self.add_song_track),
                                   QLabel("Loop"), self.loop_start, QLabel("to"), self.loop_end,
                                   button("− Block", lambda: self.resize_song_block(-1)),
                                   button("+ Block", lambda: self.resize_song_block(1)),
                                   button("Duplicate", self.duplicate_song_block),
                                   button("Delete", self.delete_song_block))
        self.arrange_options.hide()
        layout.addWidget(self.arrange_options)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.ExtendedSelection)
        self.table.setToolTip("Enter / Space: place. Delete: remove. Ctrl+C/V: copy/paste. Ctrl+D: duplicate.")
        self.table.setAccessibleName("Composition blocks and piano notes")
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.table.horizontalHeader().setMinimumSectionSize(20)
        self.table.horizontalHeader().setDefaultSectionSize(studio.prefs.value("beatGridWidth", 34, type=int))
        self.table.cellClicked.connect(self.click_cell)
        from PyQt5.QtWidgets import QWidget
        self.library_panel = QWidget()
        self.library_panel.setMaximumWidth(170)
        library_layout = QVBoxLayout(self.library_panel)
        library_layout.setContentsMargins(0, 0, 0, 0)
        library_layout.addWidget(self.search)
        library_layout.addWidget(self.library)
        library_layout.addWidget(button("Add lane", self.add_voice))
        library_layout.addWidget(button("Audition sound", self.audition_voice))
        center = row(self.library_panel, self.brick, self.takes, self.table)
        center.layout().setStretchFactor(self.table, 1)
        layout.addWidget(center, 1)
        self.waveform = QLabel()
        self.waveform.setAccessibleName("Selected slice within the source waveform")
        self.waveform.hide()
        layout.addWidget(self.waveform)
        self.table.currentCellChanged.connect(lambda *_: self.draw_waveform())
        self.note = QLabel("Click or press Enter to place a block. Open Piano roll to edit pitched notes and chords.")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        layout.addWidget(row(button("Audition row", self.audition),
                             button("Slice boundaries…", self.boundaries),
                             button("Hit settings…", self.hit_settings),
                             button("Undo", lambda: self.restore(self.history, self.future)),
                             button("Redo", lambda: self.restore(self.future, self.history))))
        send_timeline = button("Send to timeline", lambda: self.output("timeline"))
        send_timeline.setObjectName("hot")
        layout.addWidget(row(button("Save pattern…", self.save),
                             button("Zoom −", lambda: self.zoom(-6)), button("Zoom +", lambda: self.zoom(6)),
                             button("Repeat bar", self.repeat_bar),
                             button("Library", lambda: self.library_panel.setVisible(not self.library_panel.isVisible())),
                             button("Export WAV…", lambda: self.output("export")),
                             send_timeline,
                             button("Close", self.reject)))
        self.redraw()
        QTimer.singleShot(0, self.sampler.prepare)

    def jam(self):
        if self.jam_snapshot is None:
            self.jam_snapshot = (copy.deepcopy(self.pattern), list(self.history), list(self.future))
            self.note.setText("Jam active. Audition or edit freely. Choose Test / Jam to keep or discard edits.")
            return
        choice = QMessageBox.question(self, "End jam", "Keep the temporary edits in Beat Lab?",
                                      QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
        if choice == QMessageBox.Cancel:
            return
        self.stop_preview()
        if choice == QMessageBox.No:
            self.pattern, self.history, self.future = self.jam_snapshot
            self.redraw()
        self.jam_snapshot = None
        self.note.setText("Jam ended. Save the pattern to keep accepted edits in the project.")

    def eventFilter(self, watched, event):
        from PyQt5.QtCore import QEvent
        from PyQt5.QtWidgets import QAbstractSpinBox, QTextEdit, QPlainTextEdit
        if event.type() not in (QEvent.KeyPress, QEvent.KeyRelease) or not self.isActiveWindow():
            return False
        focus = QApplication.focusWidget()
        if not self.isVisible() or not focus or (focus is not self and not self.isAncestorOf(focus)):
            return False
        if focus.window() is not self.window():
            return False
        if isinstance(focus, (QLineEdit, QAbstractSpinBox, QTextEdit, QPlainTextEdit)):
            return False
        if event.isAutoRepeat() or event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            return False
        key = event.text().upper()
        pad_mode = self.show_pads.isChecked() and self.sampler.keyboard.isChecked()
        number = self.sampler.pad_for(key) if pad_mode and key else None
        if event.type() == QEvent.KeyRelease:
            if number is not None:
                if self.sampler.pad(number).get("gate"):
                    self.sampler.release(number)
                return True
            return False
        if event.key() == Qt.Key_Escape and pad_mode:
            self.sampler.keyboard.setChecked(False)
            return True
        if event.key() == Qt.Key_Space and (pad_mode or not self.table.hasFocus()):
            self.play_pause()
            return True
        if pad_mode and event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.sampler.record.toggle()
            return True
        if number is not None:
            self.sampler.trigger(number)
            return True
        return False

    def done(self, value):
        QApplication.instance().removeEventFilter(self)
        self.sampler.stop()
        super().done(value)

    def redraw(self):
        position = self.table.currentRow(), self.table.currentColumn()
        for field, value in ((self.bpm, self.pattern["bpm"]), (self.bars, self.pattern["bars"]),
                             (self.swing, self.pattern["swing"] * 100)):
            field.blockSignals(True)
            field.setValue(value)
            field.blockSignals(False)
        for field, value in ((self.key, self.pattern.get("key", 0)),
                             (self.scale, self.pattern.get("scale", "Major")),
                             (self.signature, self.pattern.get("meter", "4/4")),
                             (self.lock_scale, self.pattern.get("scale_lock", False))):
            blocked = field.blockSignals(True)
            if isinstance(value, bool):
                field.setChecked(value)
            elif isinstance(value, str):
                field.setCurrentText(value)
            else:
                field.setCurrentIndex(value)
            field.blockSignals(blocked)
        piano = self.mode.currentIndex() == 2
        self.piano_tools.setVisible(piano)
        self.sample_tools.setVisible(not piano)
        selection = self.lane_picker.currentData()
        self.lane_picker.blockSignals(True)
        self.lane_picker.clear()
        for lane, instrument in enumerate(self.pattern["lanes"]):
            if instrument.get("voice") in PITCHED:
                self.lane_picker.addItem(instrument["name"], lane)
        if (index := self.lane_picker.findData(selection)) >= 0:
            self.lane_picker.setCurrentIndex(index)
        self.lane_picker.blockSignals(False)
        if self.mode.currentIndex() == 4:
            self.redraw_arrangement()
            self.draw_waveform()
            self.sampler.refresh()
            return
        self.table.clearSpans()
        self.table.setRowCount(24 if piano else len(self.pattern["lanes"]))
        bar = steps_per_bar(self.pattern)
        _, division = meter(self.pattern)
        self.table.setColumnCount(self.pattern["bars"] * bar)
        self.table.setVerticalHeaderLabels(
            [note_name(self.row_note(i)) for i in range(24)] if piano
            else [lane["name"] for lane in self.pattern["lanes"]])
        self.table.setHorizontalHeaderLabels([
            f"{i//bar+1}.{i%bar//division+1}" if i % division == 0 else "·"
            for i in range(self.table.columnCount())
        ])
        instrument = self.lane_picker.currentData()
        tails = set()
        if not piano:
            for ref, hit in self.pattern["hits"].items():
                lane, step = map(int, ref.split(":"))
                instrument = self.pattern["lanes"][lane]
                if instrument.get("source_bpm"):
                    length = instrument["duration"] * instrument["source_bpm"] / 15
                    length = hit.get("steps", round(length))
                    tails.update((lane, i) for i in range(step+1, min(step+length, self.table.columnCount())))
        self.table.setUpdatesEnabled(False)
        for lane in range(self.table.rowCount()):
            for step in range(self.table.columnCount()):
                hit = self.pattern["hits"].get(f"{instrument if piano else lane}:{step}")
                active = hit is not None
                if piano:
                    active = active and self.row_note(lane) in hit.get("notes", [self.default_note(instrument)])
                label = ("▰" if piano or not hit or not hit.get("notes") else
                         note_name(hit["notes"][0]) if len(hit["notes"]) == 1 else "♬") if active else ""
                item = QTableWidgetItem(label)
                item.setTextAlignment(Qt.AlignCenter)
                base = "#272333" if piano and self.in_scale(self.row_note(lane)) else "#1D2027"
                background = (("#466e69" if lane % 2 else "#62528c") if active else
                              "#3c3c57" if (lane, step) in tails else
                              "#3c3c57" if step % bar == 0 else
                              "#30313b" if step % division == 0 else base)
                item.setBackground(QColor(background))
                item.setData(Qt.AccessibleTextRole, f"{self.table.verticalHeaderItem(lane).text()}, step {step+1}, " +
                             ("placed" if active else "empty"))
                self.table.setItem(lane, step, item)
        if position[0] >= 0 and position[0] < self.table.rowCount() and position[1] < self.table.columnCount():
            self.table.setCurrentCell(*position)
        self.table.setUpdatesEnabled(True)
        self.draw_waveform()
        self.sampler.refresh()

    def zoom(self, offset):
        header = self.table.horizontalHeader()
        width = max(22, min(72, header.defaultSectionSize() + offset))
        header.setDefaultSectionSize(width)
        self.studio.prefs.setValue("beatGridWidth", width)

    def change_view(self, index):
        self.takes.setVisible(index == 4)
        self.arrange_options.setVisible(index == 4)
        self.table.setDragEnabled(index == 4)
        self.redraw()
        if index == 2:
            self.choose_instrument(index)

    def arrangement_bar(self, column):
        snap = {"Bar": 1, "2 bars": 2, "4 bars": 4}[self.arrange_snap.currentText()]
        return max(0, int(column) // snap * snap)

    def redraw_arrangement(self):
        arrangement = ensure_arrangement(self.pattern)
        self.table.clearSpans()
        self.table.setRowCount(len(arrangement["tracks"]))
        self.table.setColumnCount(arrangement["bars"])
        self.table.setVerticalHeaderLabels(arrangement["tracks"])
        self.table.setHorizontalHeaderLabels([f"Bar {i + 1}" for i in range(arrangement["bars"])])
        self.table.horizontalHeader().setDefaultSectionSize(max(54, self.table.horizontalHeader().defaultSectionSize()))
        self.table.setUpdatesEnabled(False)
        sources = take_sources(self.pattern)
        loop_start, loop_end = arrangement["loop_start"], arrangement["loop_end"]
        for track in range(len(arrangement["tracks"])):
            for bar in range(arrangement["bars"]):
                item = QTableWidgetItem("" if bar % 4 else "·")
                inside = loop_start <= bar < loop_end
                color = "#263431" if inside and bar % 4 else "#20222a" if bar % 4 else "#292b36"
                item.setBackground(QColor(color))
                item.setData(Qt.AccessibleTextRole, f"{arrangement['tracks'][track]}, bar {bar + 1}, "
                             f"{'inside loop, ' if inside else ''}empty")
                self.table.setItem(track, bar, item)
        for block in arrangement["blocks"]:
            slot = block["slot"]
            source = sources.get(slot, {})
            missing = not source or not source.get("hits") or self.pattern.get("take_ids", {}).get(slot) != block.get("take_id")
            label = source.get("name") or f"Take {slot}"
            if missing:
                label = "Missing take"
            item = QTableWidgetItem(f"{slot} · {label}"[:28])
            item.setBackground(QColor("#514276" if not missing else "#63383c"))
            item.setForeground(QColor("#E4E5EC"))
            status = "missing or empty take" if missing else f"{block['length_bars']} bars"
            item.setToolTip(f"Take {slot} · bar {block['start_bar'] + 1} · {status}. Drag to move; use block controls to resize.")
            item.setData(Qt.UserRole, block["id"])
            item.setData(Qt.AccessibleTextRole, f"Take {slot}, {status}, track {block['track'] + 1}, bar {block['start_bar'] + 1}")
            row, column = block["track"], block["start_bar"]
            self.table.setItem(row, column, item)
            if block["length_bars"] > 1:
                self.table.setSpan(row, column, 1, block["length_bars"])
        self.table.setUpdatesEnabled(True)
        for field, value in ((self.song_bars, arrangement["bars"]),
                             (self.loop_start, arrangement["loop_start"] + 1),
                             (self.loop_end, arrangement["loop_end"])):
            field.blockSignals(True)
            field.setValue(value)
            field.blockSignals(False)

    def arrange_take(self, slot, column, track=0):
        candidate = copy.deepcopy(self.pattern)
        try:
            ensure_arrangement(candidate)
            block = add_block(candidate, slot, track, self.arrangement_bar(column))
        except (ValueError, IndexError) as error:
            self.note.setText(str(error))
            return False
        self.remember()
        self.pattern = candidate
        self.redraw()
        self.table.setCurrentCell(track, block["start_bar"])
        return True

    def selected_song_block(self):
        arrangement = self.pattern.get("song_arrangement", {})
        row, column = self.table.currentRow(), self.table.currentColumn()
        return next((block for block in arrangement.get("blocks", [])
                     if block.get("track") == row and
                     block.get("start_bar", 0) <= column < block.get("start_bar", 0) + block.get("length_bars", 0)), None)

    def copy_song_block(self):
        block = self.selected_song_block()
        self.copied_song_block = copy.deepcopy(block) if block else None

    def paste_song_block(self):
        source = self.copied_song_block
        arrangement = self.pattern.get("song_arrangement")
        track, start = self.table.currentRow(), self.table.currentColumn()
        if source is None or arrangement is None or not 0 <= track < len(arrangement["tracks"]):
            return
        duplicate = {**source, "id": uid(), "track": track, "start_bar": start}
        end = start + duplicate["length_bars"]
        if end > MAX_SONG_BARS:
            self.note.setText(f"Song timeline cannot exceed {MAX_SONG_BARS} bars.")
            return
        candidate = copy.deepcopy(arrangement)
        if end > candidate["bars"]:
            candidate["bars"] = end
            candidate["loop_end"] = end
        candidate["blocks"].append(duplicate)
        try:
            validate_arrangement(candidate, self.pattern.get("take_ids"), self.pattern.get("id"))
        except ValueError as error:
            self.note.setText(str(error))
            return
        self.remember()
        self.pattern["song_arrangement"] = candidate
        self.redraw()

    def add_song_track(self):
        arrangement = ensure_arrangement(self.pattern)
        if len(arrangement["tracks"]) >= MAX_TRACKS:
            self.note.setText(f"A song can contain up to {MAX_TRACKS} tracks.")
            return
        self.remember()
        arrangement["tracks"].append(f"Track {len(arrangement['tracks']) + 1}")
        self.redraw()

    def set_song_bars(self, value):
        arrangement = self.pattern.get("song_arrangement")
        if arrangement is None:
            return
        value = int(value)
        if value < max((b["start_bar"] + b["length_bars"] for b in arrangement["blocks"]), default=1):
            self.note.setText("Remove or shorten blocks past the new song end first.")
            self.redraw()
            return
        if arrangement["bars"] == value:
            return
        self.remember()
        arrangement["bars"] = value
        arrangement["loop_end"] = min(max(arrangement["loop_end"], 1), value)
        arrangement["loop_start"] = min(arrangement["loop_start"], arrangement["loop_end"] - 1)
        self.redraw()

    def set_song_loop(self, start=None, end=None):
        arrangement = self.pattern.get("song_arrangement")
        if arrangement is None:
            return
        new_start = arrangement["loop_start"] if start is None else int(start)
        new_end = arrangement["loop_end"] if end is None else int(end)
        if not 0 <= new_start < new_end <= arrangement["bars"]:
            self.note.setText("Loop end must be after loop start and within the song.")
            self.redraw()
            return
        if (new_start, new_end) != (arrangement["loop_start"], arrangement["loop_end"]):
            self.remember()
            arrangement["loop_start"], arrangement["loop_end"] = new_start, new_end
            self.redraw()

    def move_song_block(self, block_id, track, start_bar):
        arrangement = self.pattern.get("song_arrangement")
        block = next((b for b in arrangement.get("blocks", []) if b.get("id") == block_id), None) if arrangement else None
        if block is None or not 0 <= track < len(arrangement["tracks"]):
            return False
        start_bar = self.arrangement_bar(start_bar)
        moved = {**block, "track": track, "start_bar": start_bar}
        if start_bar + moved["length_bars"] > arrangement["bars"]:
            self.note.setText("Add song bars before moving this block there.")
            return False
        candidate = copy.deepcopy(arrangement)
        candidate["blocks"] = [moved if item["id"] == block_id else item for item in candidate["blocks"]]
        try:
            validate_arrangement(candidate, self.pattern.get("take_ids"), self.pattern.get("id"))
        except ValueError as error:
            self.note.setText(str(error))
            return False
        self.remember()
        block.update(track=track, start_bar=start_bar)
        self.redraw()
        return True

    def resize_song_block(self, delta):
        block = self.selected_song_block()
        if block is None:
            self.note.setText("Select a song block first.")
            return
        length = block["length_bars"] + int(delta)
        if not 1 <= length <= 16 or block["start_bar"] + length > self.pattern["song_arrangement"]["bars"]:
            self.note.setText("A block must fit within the song and can be 1–16 bars long.")
            return
        candidate = copy.deepcopy(self.pattern["song_arrangement"])
        next(item for item in candidate["blocks"] if item["id"] == block["id"])["length_bars"] = length
        try:
            validate_arrangement(candidate, self.pattern.get("take_ids"), self.pattern.get("id"))
        except ValueError as error:
            self.note.setText(str(error))
            return
        self.remember()
        block["length_bars"] = length
        self.redraw()

    def duplicate_song_block(self):
        block = self.selected_song_block()
        if block is None:
            self.note.setText("Select a song block first.")
            return
        arrangement = self.pattern["song_arrangement"]
        duplicate = {**block, "id": uid(), "start_bar": block["start_bar"] + block["length_bars"]}
        if duplicate["start_bar"] + duplicate["length_bars"] > arrangement["bars"]:
            self.note.setText("Add song bars before duplicating this block.")
            return
        try:
            validate_arrangement({**arrangement, "blocks": arrangement["blocks"] + [duplicate]},
                                 self.pattern.get("take_ids"), self.pattern.get("id"))
        except ValueError as error:
            self.note.setText(str(error))
            return
        self.remember()
        arrangement["blocks"].append(duplicate)
        self.redraw()

    def delete_song_block(self):
        block = self.selected_song_block()
        if block is None:
            self.note.setText("Select a song block first.")
            return
        self.remember()
        arrangement = self.pattern["song_arrangement"]
        arrangement["blocks"] = [item for item in arrangement["blocks"] if item["id"] != block["id"]]
        self.redraw()

    def resize_blocks(self, delta):
        edits = []
        for (lane, _), hit in self.selected_blocks().items():
            instrument = self.pattern["lanes"][lane]
            if instrument.get("voice") in PITCHED or instrument.get("source_bpm"):
                default = round(instrument["duration"] * instrument["source_bpm"] / 15) if instrument.get("source_bpm") else 4
                edits.append((hit, max(1, min(64, hit.get("steps", default) + delta))))
        if edits:
            self.remember()
            for hit, steps in edits:
                hit["steps"] = steps
            self.redraw()

    def choose_instrument(self, _):
        lane = self.lane_picker.currentData()
        if lane is not None:
            self.octave.setValue(2 if self.pattern["lanes"][lane].get("voice") == "Bass" else 3)
        self.redraw()

    def current_lane(self):
        if self.mode.currentIndex() == 2:
            return self.lane_picker.currentData()
        return self.table.currentRow()

    def selected_blocks(self):
        positions = [(i.row(), i.column()) for i in self.table.selectedIndexes()]
        if self.mode.currentIndex() == 2:
            lane = self.current_lane()
            if lane is None:
                return {}
            positions = [(lane, step) for _, step in positions]
        return {(lane, step): self.pattern["hits"][f"{lane}:{step}"]
                for lane, step in positions if f"{lane}:{step}" in self.pattern["hits"]}

    def copy_blocks(self):
        selected = self.selected_blocks()
        if selected:
            top = min(lane for lane, _ in selected)
            left = min(step for _, step in selected)
            self.copied = [(lane-top, step-left, copy.deepcopy(hit))
                           for (lane, step), hit in selected.items()]

    def paste_blocks(self, offset=False):
        lane = self.current_lane()
        step = self.table.currentColumn()
        if lane is None or lane < 0 or step < 0 or not self.copied:
            return
        if offset:
            step += 1 + max(s for _, s, _ in self.copied)
        cells = {f"{lane+r}:{step+s}": copy.deepcopy(hit) for r, s, hit in self.copied
                 if lane+r < len(self.pattern["lanes"]) and step+s < self.table.columnCount()}
        if cells:
            self.remember()
            self.pattern["hits"].update(cells)
            self.redraw()

    def move_blocks(self, shift):
        selected = self.selected_blocks()
        if not selected:
            return
        hits = self.pattern["hits"]
        moved = {(lane, step+shift): value for (lane, step), value in selected.items()}
        if any(step < 0 or step >= self.table.columnCount() or
               ((lane, step) not in selected and f"{lane}:{step}" in hits)
               for lane, step in moved):
            return
        self.remember()
        for lane, step in selected:
            del hits[f"{lane}:{step}"]
        for (lane, step), value in moved.items():
            hits[f"{lane}:{step}"] = value
        column = self.table.currentColumn()
        row = self.table.currentRow()
        self.redraw()
        self.table.setCurrentCell(row, column+shift)

    def repeat_bar(self):
        width = steps_per_bar(self.pattern)
        source = max(0, self.table.currentColumn()) // width
        end = self.pattern["bars"] * width
        if self.pattern["bars"] >= 16:
            self.note.setText("The pattern already has 16 bars.")
            return
        self.remember()
        extra = {}
        for key, hit in self.pattern["hits"].items():
            lane, step = map(int, key.split(":"))
            bar, offset = divmod(step, width)
            if bar == source:
                extra[f"{lane}:{end+offset}"] = copy.deepcopy(hit)
        self.pattern["bars"] += 1
        self.pattern["hits"].update(extra)
        self.redraw()

    def delete_blocks(self):
        if self.mode.currentIndex() == 4:
            self.delete_song_block()
            return
        if self.mode.currentIndex() == 2:
            for index in self.table.selectedIndexes():
                if index.data(Qt.AccessibleTextRole).endswith("placed"):
                    self.toggle_hit(index.row(), index.column())
            return
        selected = self.selected_blocks()
        if selected:
            self.remember()
            for lane, step in selected:
                del self.pattern["hits"][f"{lane}:{step}"]
            self.redraw()

    def row_note(self, row):
        return (int(self.octave.value()) + 1) * 12 + 23 - row

    def in_scale(self, note):
        return (note - self.pattern.get("key", 0)) % 12 in SCALES[self.pattern.get("scale", "Major")]

    def default_note(self, lane):
        base = 36 if self.pattern["lanes"][lane].get("voice") == "Bass" else 60
        return base + self.pattern.get("key", 0)

    def musical_setting(self, key, value):
        self.setting(key, value)
        self.redraw()

    def change_meter(self, value):
        if value == self.pattern.get("meter", "4/4"):
            return
        beats, division = METERS[value]
        last = max((int(key.split(":")[1]) for key in self.pattern["hits"]), default=0)
        required = last // (beats * division) + 1
        if required > 16:
            self.note.setText("This meter needs more than 16 bars to preserve your blocks.")
            self.redraw()
            return
        self.setting("meter", value)
        self.pattern["bars"] = max(required, self.pattern["bars"])
        self.redraw()

    def filter_library(self, value):
        for i in range(self.library.count()):
            item = self.library.item(i)
            item.setHidden(value.casefold() not in item.text().casefold())

    def add_voice(self):
        item = self.library.currentItem()
        if not item or item.isHidden() or len(self.pattern["lanes"]) >= 16:
            return
        voice = item.data(Qt.UserRole)
        self.remember()
        self.pattern["lanes"].append(dict(name=voice, voice=voice))
        self.redraw()
        lane = len(self.pattern["lanes"])-1
        if self.mode.currentIndex() == 2 and voice in PITCHED:
            self.lane_picker.setCurrentIndex(self.lane_picker.findData(lane))
        elif self.mode.currentIndex() != 2:
            self.table.setCurrentCell(lane, 0)

    def place_sound(self, voice, step):
        lanes = self.pattern["lanes"]
        lane = next((i for i, sound in enumerate(lanes) if sound.get("voice") == voice), None)
        if lane is None and len(lanes) >= 16:
            self.note.setText("All 16 lanes are in use.")
            return
        self.remember()
        if lane is None:
            lane = len(lanes)
            lanes.append(dict(name=voice, voice=voice))
        self.pattern["hits"].setdefault(f"{lane}:{step}", {})
        self.redraw()
        self.table.setCurrentCell(lane, step)

    def audition_voice(self):
        item = self.library.currentItem()
        if item and not item.isHidden():
            voice = item.data(Qt.UserRole)
            pattern = new_pattern(self.pattern["bpm"])
            pattern.update(lanes=[dict(name=voice, voice=voice)], hits={"0:0": {}})
            self.output("preview", pattern, audition=True)

    def tap(self):
        import time
        now = time.monotonic()
        if self.taps and now-self.taps[-1] > 2:
            self.taps.clear()
        self.taps = (self.taps + [now])[-5:]
        if len(self.taps) > 1 and self.taps[-1] > self.taps[0]:
            self.bpm.setValue(round(60*(len(self.taps)-1)/(self.taps[-1]-self.taps[0])))

    def play_pause(self):
        if self.sampler.record.isChecked():
            self.stop_preview()
        if self.studio.beat_preview and self.studio.player:
            self.paused = not self.paused
            self.studio.output.pause(self.paused or not self.studio.player.running)
            if self.paused:
                self.studio.timer.stop()
                self.note.setText("Preview paused.")
            else:
                self.studio.timer.start()
                self.note.setText("Playing preview.")
        else:
            self.output("preview")

    def chord(self):
        lane = self.lane_picker.currentData()
        if lane is None:
            self.note.setText("Add a pitched instrument from the library first.")
            return
        shapes = {"Major": (0, 4, 7), "Minor": (0, 3, 7), "Diminished": (0, 3, 6),
                  "Augmented": (0, 4, 8), "Sus2": (0, 2, 7), "Sus4": (0, 5, 7),
                  "Dominant 7": (0, 4, 7, 10), "Major 7": (0, 4, 7, 11),
                  "Minor 7": (0, 3, 7, 10), "Add9": (0, 4, 7, 14)}
        quality, ok = QInputDialog.getItem(self, "Chord", "Quality", list(shapes), 0, False)
        if not ok:
            return
        inversion, ok = QInputDialog.getInt(self, "Chord inversion", "Inversion", 0, 0,
                                           len(shapes[quality])-1)
        if not ok:
            return
        root = self.row_note(self.table.currentRow()) if self.table.currentRow() >= 0 else self.default_note(lane)
        notes = [root + interval + (12 if i < inversion else 0)
                 for i, interval in enumerate(shapes[quality])]
        if any(n > 127 for n in notes) or (self.lock_scale.isChecked() and not all(map(self.in_scale, notes))):
            self.note.setText("This chord is outside the current scale or playable range.")
            return
        self.remember()
        self.pattern["hits"][f"{lane}:{max(0, self.table.currentColumn())}"] = dict(notes=sorted(notes), steps=4)
        self.redraw()

    def progression(self):
        lane = self.lane_picker.currentData()
        if lane is None:
            self.note.setText("Add a pitched instrument from the library first.")
            return
        degrees = SCALES[self.pattern.get("scale", "Major")]
        if len(degrees) != 7:
            self.note.setText("Choose a seven-note scale to build diatonic triads.")
            return
        options = {"I–V–vi–IV": (0, 4, 5, 3), "I–IV–V": (0, 3, 4),
                   "ii–V–I": (1, 4, 0), "vi–IV–I–V": (5, 3, 0, 4),
                   "i–VI–III–VII": (0, 5, 2, 6), "i–iv–v": (0, 3, 4)}
        choice, ok = QInputDialog.getItem(self, "Diatonic progression", "Scale degrees",
                                          list(options), 0, False)
        if not ok:
            return
        self.remember()
        bar = steps_per_bar(self.pattern)
        first = max(0, self.table.currentColumn()) // bar
        sequence = options[choice]
        count = min(16-first, len(sequence))
        self.pattern["bars"] = max(self.pattern["bars"], first+count)
        for i, degree in enumerate(sequence[:count]):
            tones = [self.default_note(lane) + degrees[n%7] + 12*(n//7)
                     for n in (degree, degree+2, degree+4)]
            self.pattern["hits"][f"{lane}:{(first+i)*bar}"] = dict(notes=tones, steps=bar)
        self.redraw()

    def draw_waveform(self):
        i = -1 if self.mode.currentIndex() == 2 else self.table.currentRow()
        lane = (self.sampler.pad(self.sampler.selected) if self.show_pads.isChecked() and self.sampler.pad(self.sampler.selected).get("path") else
                self.pattern["lanes"][i] if 0 <= i < len(self.pattern["lanes"]) else {})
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
        if self.pattern.get(key) != value:
            self.remember()
            self.pattern[key] = value
            if key in {"bpm", "key"} and self.sampler.isVisible():
                QTimer.singleShot(0, self.sampler.prepare)

    def resize_pattern(self, value):
        bars = int(value)
        if bars == self.pattern["bars"]:
            return
        self.setting("bars", bars)
        self.pattern["hits"] = {k: h for k, h in self.pattern["hits"].items()
                                if int(k.split(":")[1]) < bars * steps_per_bar(self.pattern)}
        self.redraw()

    def click_cell(self, lane, step):
        if self.mode.currentIndex() == 4:
            return
        if not QApplication.keyboardModifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
            self.toggle_hit(lane, step)

    def toggle_hit(self, lane, step):
        if self.mode.currentIndex() == 2:
            instrument = self.lane_picker.currentData()
            if instrument is None:
                self.note.setText("Add a pitched instrument from the library first.")
                return
            note = self.row_note(lane)
            key = f"{instrument}:{step}"
            hits = self.pattern["hits"]
            hit = hits.get(key)
            tones = list(hit.get("notes", [self.default_note(instrument)])) if hit is not None else []
            if note not in tones and (len(tones) >= 8 or (self.lock_scale.isChecked() and not self.in_scale(note))):
                return
            self.remember()
            if note in tones:
                tones.remove(note)
            else:
                tones.append(note)
            if tones:
                hits[key] = {**(hit or {}), "notes": sorted(tones)}
            else:
                hits.pop(key, None)
            self.redraw()
            return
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
        if (self.pattern["hits"] or self.pattern.get("takes")) and QMessageBox.question(
            self, "Load preset", "Replace the lanes and all patterns with the starter groove? Pad banks are kept."
        ) != QMessageBox.Yes:
            return
        self.remember()
        self.pattern["lanes"] = new_pattern(self.pattern["bpm"])["lanes"]
        self.pattern.pop("takes", None)
        self.pattern["active_take"] = "A"
        self.pattern["hits"] = {
            f"{lane}:{steps_per_bar(self.pattern)*bar+step}": {}
            for lane, steps in enumerate(PRESETS[self.preset.currentText()])
            for bar in range(self.pattern["bars"]) for step in steps
            if step < steps_per_bar(self.pattern)
        }
        self.redraw()

    def import_audio(self, slices, replace=None, transient=False):
        path = QFileDialog.getOpenFileName(self, "Choose a sample")[0]
        if not path:
            return
        studio = self.studio
        if self.pending:
            self.note.setText("Wait for the current Beat Lab sample analysis.")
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
            used.update(lane.get("path") for bank in self.pattern.get("pad_banks", {}).values()
                        for lane in bank.values())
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
            self.pending = False
            self.setEnabled(True)

        studio.job(work, complete, False, finished=reset, label="Beat Lab analysis")

    def reject(self):
        if self.pending:
            return
        if self.pattern != self.saved and QMessageBox.question(
            self, "Unsaved beat", "Close and discard edits to this pattern?"
        ) != QMessageBox.Yes:
            return
        self.stop_preview()
        super().reject()

    def stop_preview(self, reset_record=True):
        self.sampler.stop(reset_record)
        self.paused = False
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
        i = self.current_lane()
        if i is None or i < 0 or "path" not in self.pattern["lanes"][i]:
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
        key = f"{self.current_lane()}:{self.table.currentColumn()}"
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
            pan, ok = QInputDialog.getInt(self, "Pan", "Left −100 / right +100", round(hit.get("pan", 0)*100), -100, 100)
            if not ok:
                return
            duration = hit.get("steps", 8 if self.pattern["lanes"][self.current_lane()].get("choke") else 4)
            lane = self.current_lane()
            if self.pattern["lanes"][lane].get("voice") in PITCHED or "pad_id" in self.pattern["lanes"][lane]:
                duration, ok = QInputDialog.getInt(self, "Duration", "Sixteenth notes", duration, 1, 64)
                if not ok:
                    return
            self.remember()
            hit.update(velocity=velocity/100, pitch=pitch, reverse=direction == "Reverse",
                       pan=pan/100, steps=duration)
            self.redraw()

    def save(self):
        if self.jam_snapshot is not None:
            self.note.setText("End Test / Jam before saving the pattern.")
            return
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
        lane = self.current_lane()
        if lane is None or lane < 0:
            self.note.setText("Select a sample row to audition.")
            return
        pattern = copy.deepcopy(self.pattern)
        pattern.update(bars=2, lanes=[pattern["lanes"][lane]], hits={"0:0": {}})
        self.output("preview", pattern, audition=True)

    def output(self, action, pattern=None, audition=False):
        studio = self.studio
        if self.jam_snapshot is not None and action != "preview":
            self.note.setText("End Test / Jam before exporting or inserting into the project.")
            return
        if self.pending:
            self.note.setText("Wait for the current Beat Lab task.")
            return
        editable_pattern = None
        if pattern is None:
            pattern = copy.deepcopy(self.pattern)
            editable_pattern = copy.deepcopy(pattern)
            arrangement = pattern.get("song_arrangement")
            if arrangement and arrangement.get("blocks"):
                try:
                    pattern = expand_arrangement(pattern)
                except ValueError as error:
                    self.note.setText(str(error))
                    return
            elif self.sampler.song.isChecked():
                try:
                    pattern = self.sampler.sequence(pattern)
                except ValueError as error:
                    self.note.setText(str(error))
                    return
        elif action == "timeline":
            editable_pattern = copy.deepcopy(pattern)
        self.sampler.stop()
        if not pattern["hits"]:
            self.note.setText("Place a hit or load a preset first.")
            return
        seconds = pattern["bars"] * steps_per_bar(pattern) * 15 / pattern["bpm"]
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

        click = action == "preview" and not audition and self.metronome.isChecked()

        def work():
            frames = render(pattern, target, studio.cancel, metronome=click)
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
                self.paused = False
                studio.stop()
                studio.loop.setChecked(False)
                studio.beat_preview = Path(target)
                try:
                    studio.launch([clip(media, 0)], until=media["duration"], loop=repeat)
                except Exception:
                    studio.stop()
                    self.note.setText("Could not open audio output.")
                else:
                    self.sampler.timer.start()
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
                studio.d.setdefault("beat_patterns", {})[pattern["id"]] = editable_pattern or pattern
                studio.d["files"].append(media["path"])
                studio.d["clips"].append(timeline_clip)

            studio.edit(insert)
            self.saved = copy.deepcopy(self.pattern)
            self.accept()

        self.run_job(work, complete)
