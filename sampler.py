"""Beat Lab's native pad surface and short-buffer audition through SDL Output."""
import copy
import subprocess
import tempfile
import wave
import time
from pathlib import Path

import numpy as np
from PyQt5.QtCore import QMimeData, QPoint, Qt, QTimer
from PyQt5.QtGui import QColor, QDrag
from PyQt5.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QFileDialog, QGridLayout, QInputDialog,
    QGroupBox, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from ui_design import TOKENS

KEYS = "1234QWERASDFZXCV"
ORDER = tuple(range(12, 16)) + tuple(range(8, 12)) + tuple(range(4, 8)) + tuple(range(4))
NAMES = ("KICK", "KICK 2", "SNARE", "SNARE LATE", "GHOST", "GHOST 2", "RIDE", "CRASH",
         "BAR 1a", "BAR 1b", "BAR 2a", "BAR 2b", "BAR 3a", "BAR 3b", "BAR 4a", "BAR 4b")
COLORS = ("#844C39", "#897037", "#366D70", "#555981")
PAD_MIME = "application/x-fusion-pad"
SLOTS = "ABCDEF"


def amen_slices(path, intro=0):
    """Reconstruct documented positions in beat units. Single-hit trims are editable."""
    beat = 60 / 140
    regions = [(8, .9), (10.5, .42), (9, .8), (11.5, .46),
               (9.75, .25), (10.25, .23), (10, .32), (12, .95)]
    regions.extend((2*i, 2) for i in range(8))
    return {
        str(i): dict(name=name, path=path, start=intro+start*beat, duration=length*beat,
                     source_bpm=140, choke=(i >= 8), color=COLORS[3 if i >= 8 else
                     2 if i >= 6 else 0 if i < 2 else 1])
        for i, (name, (start, length)) in enumerate(zip(NAMES, regions))
    }


def read_pad_samples(lanes):
    from beatlab import RATE, sample
    from engine import FF, SAFE

    groups = {}
    for number, lane in lanes.items():
        path = lane.get("path")
        if path:
            groups.setdefault(path, []).append((number, lane))
    decoded = {}
    for path, entries in groups.items():
        # The shared-decode path below only applies when every lane sharing
        # this file defines its own "start"/"duration" region (e.g. several
        # pads sliced from one longer recording). A whole-file sample pad
        # (as produced by a plain kit import) has neither key, so computing
        # start/end unconditionally here would raise a KeyError before the
        # entry-count check below ever got a chance to route it to the
        # simpler per-lane sample() path.
        windowed = len(entries) >= 2 and all(
            "start" in lane and "duration" in lane for _, lane in entries
        )
        if not windowed:
            for number, lane in entries:
                decoded[number] = sample(lane)
            continue
        start = min(lane["start"] for _, lane in entries)
        end = max(lane["start"] + lane["duration"] for _, lane in entries)
        if not 0 <= start < end <= 86404 or end-start > 12:
            for number, lane in entries:
                decoded[number] = sample(lane)
            continue
        if not Path(path).is_absolute() or not Path(path).is_file():
            raise ValueError(f"Missing pad source: {path}")
        raw = subprocess.check_output(
            FF + SAFE + ["-ss", str(start), "-i", path, "-t", str(end-start),
                         "-map", "0:a:0", "-ac", "2", "-ar", str(RATE), "-f", "f32le", "-"],
            timeout=30,
        )
        pcm = np.frombuffer(raw, "<f4").reshape(-1, 2)
        for number, lane in entries:
            first = round((lane["start"]-start)*RATE)
            last = first+round(lane["duration"]*RATE)
            if first >= len(pcm):
                raise ValueError(f"{lane['name']} starts after the end of its source.")
            decoded[number] = pcm[first:last]
    return decoded


def pad_pcm(lane, bpm, raw):
    from beatlab import RATE

    ratio = 2 ** (lane.get("tune", 0) / 12)
    tempo = bpm / lane["source_bpm"] if lane.get("fit", True) and lane.get("source_bpm") else 1
    if tempo != 1 and lane.get("warp"):
        from engine import FF
        stages = []
        while tempo < .5:
            stages.append("atempo=0.5")
            tempo *= 2
        while tempo > 2:
            stages.append("atempo=2")
            tempo /= 2
        stages.append(f"atempo={tempo}")
        pcm = subprocess.check_output(
            FF + ["-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", "pipe:0",
                  "-af", ",".join(stages), "-f", "f32le", "pipe:1"],
            input=raw.astype("<f4").tobytes(), timeout=15,
        )
        raw = np.frombuffer(pcm, "<f4").reshape(-1, 2)
    else:
        ratio *= tempo
    if ratio != 1:
        indexes = np.arange(0, len(raw), ratio)
        raw = np.column_stack([np.interp(indexes, np.arange(len(raw)), channel) for channel in raw.T])
    if lane.get("reverse"):
        raw = raw[::-1]
    n = len(raw)
    pan = lane.get("pan", 0) / 100
    pcm = (raw * (lane.get("volume", 100) / 100)
           * np.array([min(1, 1-pan), min(1, 1+pan)], dtype=np.float32)).astype(np.float32)
    cutoff = lane.get("cutoff", 100)
    if cutoff < 100 and n > 2:
        hz = 100 * 200**(cutoff / 100)
        spectrum = np.fft.rfft(pcm, axis=0)
        frequency = np.fft.rfftfreq(n, 1/RATE)
        pcm = np.fft.irfft(spectrum / np.sqrt(1+(frequency[:, None]/hz)**4), n=n, axis=0).astype(np.float32)
    attack = min(n, max(1, round(lane.get("attack", 0)*RATE/1000), 48))
    release = min(n, max(48, round(lane.get("decay", 2)*RATE/1000)))
    pcm[:attack] *= np.linspace(0, 1, attack)[:, None]
    pcm[-release:] *= np.linspace(1, 0, release)[:, None]
    delay = round(.18*RATE)
    if n > delay and lane.get("delay", 0):
        pcm[delay:] += pcm[:-delay] * (lane["delay"] / 130)
    if lane.get("reverb", 0):
        original = pcm.copy()
        for milliseconds, gain in ((29, .5), (47, .32), (73, .2)):
            offset = round(milliseconds*RATE/1000)
            if n > offset:
                pcm[offset:] += original[:-offset, ::-1] * gain * lane["reverb"]/100
    return pcm


class Pad(QPushButton):
    def __init__(self, sampler, number):
        super().__init__()
        self.sampler = sampler
        self.number = number
        self.setAutoDefault(False)
        self.setMinimumSize(86, 59)
        self.setFocusPolicy(Qt.TabFocus)
        self.clicked.connect(self.play)

    def play(self):
        self.sampler.trigger(self.number)

    def mousePressEvent(self, event):
        self.origin = event.pos()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if self.sampler.pad(self.number).get("gate"):
            QTimer.singleShot(45, lambda: self.sampler.release(self.number))

    def mouseMoveEvent(self, event):
        if (event.buttons() & Qt.LeftButton and self.sampler.pad(self.number)
                and (event.pos()-getattr(self, "origin", QPoint())).manhattanLength() >= QApplication.startDragDistance()):
            mime = QMimeData()
            mime.setData(PAD_MIME, str(self.number).encode())
            drag = QDrag(self)
            drag.setMimeData(mime)
            self.setDown(False)
            drag.exec_(Qt.CopyAction)
            return
        super().mouseMoveEvent(event)


class Sampler(QWidget):
    def __init__(self, lab, button, row, spin):
        super().__init__(lab)
        self.lab = lab
        self.bank = lab.pattern.get("active_bank", "A")
        if self.bank not in "ABCDE" or len(self.bank) != 1:
            self.bank = "A"
        self.selected = 0
        self.pcm = {}
        self.cache_key = None
        self.voices = []
        self.origin = None
        self.last_tick = -1
        self.backing = None
        self.backing_frames = 0
        self.timer = QTimer(self, interval=8)
        self.timer.timeout.connect(self.pump)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        left = QGroupBox("Pads")
        grid = QGridLayout(left)
        grid.setContentsMargins(8, 8, 8, 8)
        grid.setRowStretch(5, 1)
        self.banks = QComboBox()
        self.banks.addItems(["A · Amen Chops", "B · Percussion", "C · Bass & synth", "D · Melodic", "E · Custom"])
        names = lab.pattern.get("kit_metadata", {}).get("banks", {})
        for bank, name in names.items():
            if bank in tuple("ABCDE") and isinstance(name, str):
                self.banks.setItemText("ABCDE".index(bank), f"{bank} · {name}")
        self.banks.setCurrentIndex("ABCDE".index(self.bank))
        self.banks.currentIndexChanged.connect(self.switch_bank)
        self.keyboard = QCheckBox("Pad keys")
        self.keyboard.setToolTip("Play 1–4, Q–R, A–F, Z–V. Escape exits pad mode.")
        grid.addWidget(row(self.banks, self.keyboard, button("Remap…", self.remap)), 0, 0, 1, 4)
        self.pads = {}
        for i, number in enumerate(ORDER):
            pad = Pad(self, number)
            self.pads[number] = pad
            grid.addWidget(pad, i//4+1, i%4)
        right = QGroupBox("Transport and sampler")
        controls = QVBoxLayout(right)
        self.record = QCheckBox("Record")
        self.record.toggled.connect(self.start_record)
        self.overdub = QCheckBox("Overdub")
        self.overdub.setChecked(True)
        self.quant = QComboBox()
        self.quant.addItems(["1/16", "1/8", "1/4", "Off"])
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(9)
        self.slots = QComboBox()
        self.slots.addItems(list(SLOTS))
        self.slots.currentTextChanged.connect(self.select_pattern)
        self.song = QCheckBox("Chain A–F")
        self.kit_patterns = []
        self.kit_arrangement = None
        self.kit_pattern = QComboBox()
        self.kit_pattern.setMinimumContentsLength(14)
        self.kit_pattern.addItem("No kit patterns")
        self.kit_pattern.setEnabled(False)
        self.kit_song = button("Load song", self.load_kit_song)
        self.kit_song.setEnabled(False)
        controls.addWidget(row(button("Play / pause", lab.play_pause), button("Stop", lab.stop_preview),
                               self.record, self.overdub))
        controls.addWidget(row(QLabel("BPM"), button("−", lab.bpm.stepDown), lab.bpm, button("+", lab.bpm.stepUp), button("Tap", lab.tap), QLabel("Bars"), lab.bars,
                               QLabel("Swing"), lab.swing))
        controls.addWidget(row(QLabel("Pattern"), self.slots, QLabel("Quantize"), self.quant,
                               lab.repeat, lab.metronome, self.song))
        controls.addWidget(row(button("Clear pattern", self.clear),
                               button("Add Amen loop", self.amen_loop),
                               button("Undo", lambda: lab.restore(lab.history, lab.future)),
                               button("Redo", lambda: lab.restore(lab.future, lab.history))))
        controls.addWidget(self.progress)
        controls.addWidget(row(button("Import Amen source…", lambda: self.browse(True)),
                               button("Assign sample…", lambda: self.browse(False)),
                               button("Chop sample…", self.browse_chops), button("Trim pad…", self.trim),
                               button("Prefabs…", lambda: lab.studio.showPrefabs(self))))
        controls.addWidget(row(button("Import kit…", self.import_kit),
                               button("Export kit…", self.export_kit), self.kit_pattern,
                               button("Load pattern", self.load_kit_pattern), self.kit_song))
        self.kit_status = QLabel()
        self.kit_status.setStyleSheet(f"color:{TOKENS['text_dim']};")
        self.kit_status.setWordWrap(True)
        controls.addWidget(self.kit_status)
        self.kit_pattern.currentIndexChanged.connect(lambda _: self.update_kit_status())
        self.caption = QLabel()
        controls.addWidget(self.caption)
        self.params = {}
        for labels in ((("tune", -12, 12, 0), ("volume", 0, 125, 100), ("pan", -100, 100, 0)),
                       (("attack", 0, 250, 0), ("decay", 2, 1000, 2), ("cutoff", 0, 100, 100)),
                       (("delay", 0, 100, 0), ("reverb", 0, 100, 0))):
            widgets = []
            for key, low, high, default in labels:
                control = spin(low, high, default, lambda v, k=key: self.change(k, int(v)), 0)
                widgets.extend([QLabel(key.capitalize()), control])
                self.params[key] = control, default
            controls.addWidget(row(*widgets))
        toggles = []
        for key in ("gate", "loop", "reverse", "fit", "warp"):
            control = QCheckBox(key.capitalize())
            control.toggled.connect(lambda v, k=key: self.change(k, v))
            self.params[key] = control, key == "fit"
            if key == "warp":
                control.setToolTip("Preserve pitch while fitting source tempo")
            toggles.append(control)
        controls.addWidget(row(*toggles, button("Color…", self.change_color)))
        controls.addStretch()
        surface = row(left, right)
        surface.layout().setStretchFactor(left, 5)
        surface.layout().setStretchFactor(right, 6)
        root.addWidget(surface)
        self.setAcceptDrops(True)
        self.refresh()

    def pad(self, number):
        configured = self.lab.pattern.get("pad_banks", {}).get(self.bank, {})
        defaults = {"B": ("Kick", "Snare", "Hat", "Clap"), "C": ("Bass", "Pluck"), "D": ("Piano", "Bell")}
        voices = defaults.get(self.bank, ())
        return configured.get(str(number), dict(name=voices[number], voice=voices[number]) if number < len(voices) else {})

    def switch_bank(self, index):
        self.bank = "ABCDE"[index]
        self.selected = 0
        self.refresh()
        if self.isVisible():
            self.prepare()

    def import_kit(self):
        from kitpack import import_kit

        if self.lab.studio.busy:
            self.lab.note.setText("Finish the active job before importing a kit.")
            return
        path = QFileDialog.getOpenFileName(self, "Import Fusion Studio kit", "", "Fusion Studio kits (*.fskit *.zip)")[0]
        if not path:
            return
        destination = Path.home() / ".local/share/fusion-studio/kits"
        self.lab.run_job(lambda: import_kit(path, destination), self.install_kit)

    def install_kit(self, imported):
        self.lab.stop_preview()
        self.lab.remember()
        for bank, data in imported["banks"].items():
            self.lab.pattern.setdefault("pad_banks", {})[bank] = data["pads"]
            self.banks.setItemText("ABCDE".index(bank), f"{bank} · {data['name']}")
        self.kit_patterns = imported["patterns"]
        self.kit_arrangement = imported.get("arrangement")
        self.kit_song.setEnabled(bool(self.kit_arrangement))
        self.kit_pattern.clear()
        if self.kit_patterns:
            self.kit_pattern.addItems(item["name"] for item in self.kit_patterns)
            self.kit_pattern.setEnabled(True)
        else:
            self.kit_pattern.addItem("No kit patterns")
            self.kit_pattern.setEnabled(False)
        metadata = self.lab.pattern.setdefault("kit_metadata", {})
        metadata["last_import"] = imported["kit"]
        metadata["banks"] = {bank: data["name"] for bank, data in imported["banks"].items()}
        self.lab.redraw()
        self.refresh()
        self.lab.note.setText(f"Loaded kit: {imported['kit']['name']}")
        QTimer.singleShot(0, self.prepare)

    def load_kit_pattern(self):
        index = self.kit_pattern.currentIndex()
        if not self.kit_patterns or not 0 <= index < len(self.kit_patterns):
            return
        pattern = self.kit_patterns[index]
        bank = pattern["bank"]
        needed = {(event.get("bank", bank), event["pad"]) for event in pattern["events"]}
        pads_by_bank = self.lab.pattern.get("pad_banks", {})
        if not needed or any(str(number) not in pads_by_bank.get(source_bank, {})
                             for source_bank, number in needed):
            self.lab.note.setText("This pattern refers to pads that are not loaded.")
            return
        self.lab.stop_preview()
        lane_for_pad = {key: i for i, key in enumerate(sorted(needed))}
        lanes = [{**pads_by_bank[source_bank][str(number)], "pad_id": f"{source_bank}:{number}"}
                 for source_bank, number in sorted(needed)]
        hits = {f"{lane_for_pad[(event.get('bank', bank), event['pad'])]}:{event['step']}":
                {"velocity": event["velocity"], "reverse": event.get("reverse", False)}
                for event in pattern["events"]}
        self.lab.remember()
        self.bank = bank
        self.banks.blockSignals(True)
        self.banks.setCurrentIndex("ABCDE".index(bank))
        self.banks.blockSignals(False)
        self.lab.pattern.update(name=pattern["name"], bpm=round(pattern["bpm"]),
                                bars=pattern["bars"], swing=0, meter="4/4",
                                lanes=lanes, hits=hits, active_bank=bank)
        self.lab.redraw()
        self.refresh()
        self.lab.note.setText(f"Loaded Beat Lab pattern: {pattern['name']}")

    def load_kit_song(self):
        if not self.kit_arrangement:
            return
        from song_arrangement import ensure_arrangement
        pattern_by_slot = {item.get("slot"): item for item in self.kit_patterns if item.get("slot")}
        referenced = {block["slot"] for block in self.kit_arrangement["blocks"]}
        if not referenced or any(slot not in pattern_by_slot for slot in referenced):
            self.lab.note.setText("This kit song refers to a take that is not included.")
            return
        bank_pad_lanes = {}
        for slot in sorted(referenced):
            definition = pattern_by_slot[slot]
            for event in definition["events"]:
                key = (event.get("bank", definition["bank"]), event["pad"])
                if key not in bank_pad_lanes:
                    pad = self.lab.pattern.get("pad_banks", {}).get(key[0], {}).get(str(key[1]))
                    if not pad:
                        self.lab.note.setText(f"Load Bank {key[0]} samples before loading this song.")
                        return
                    bank_pad_lanes[key] = {**pad, "pad_id": f"{key[0]}:{key[1]}"}
        lanes = list(bank_pad_lanes.values())
        lane_for = {key: index for index, key in enumerate(bank_pad_lanes)}
        takes = {}
        for slot in referenced:
            definition = pattern_by_slot[slot]
            hits = {}
            for event in definition["events"]:
                lane = lane_for[(event.get("bank", definition["bank"]), event["pad"])]
                hits[f"{lane}:{event['step']}"] = {
                    "velocity": event["velocity"], "reverse": event.get("reverse", False)}
            takes[slot] = {"hits": hits, "bars": definition["bars"]}
        active = "ABCDEF"[0]
        if active not in takes:
            active = sorted(takes)[0]
        self.lab.stop_preview()
        self.lab.remember()
        self.lab.pattern.update(name="Imported kit song", bpm=round(pattern_by_slot[active]["bpm"]),
                                bars=takes[active]["bars"], swing=0, meter="4/4", lanes=lanes,
                                hits=takes.pop(active)["hits"], takes=takes, active_take=active)
        self.lab.pattern.pop("take_ids", None)
        self.lab.pattern.pop("song_arrangement", None)
        song = {key: value for key, value in self.kit_arrangement.items()}
        song["tracks"] = list(song["tracks"])
        song["blocks"] = [dict(block) for block in song["blocks"]]
        ensure_arrangement(self.lab.pattern)
        ids = self.lab.pattern["take_ids"]
        for block in song["blocks"]:
            block["pattern_id"] = self.lab.pattern["id"]
            block["take_id"] = ids[block["slot"]]
        self.lab.pattern["song_arrangement"] = song
        from song_arrangement import validate_arrangement
        validate_arrangement(song, ids, self.lab.pattern["id"])
        self.lab.redraw()
        self.refresh()
        self.lab.note.setText("Loaded reusable Beat Lab song arrangement.")

    def export_kit(self):
        from kitpack import export_kit

        if self.lab.studio.busy:
            self.lab.note.setText("Finish the active job before exporting a kit.")
            return
        banks = {}
        for bank, pads in self.lab.pattern.get("pad_banks", {}).items():
            if pads:
                banks[bank] = {"name": f"Bank {bank}", "pads": pads}
        if not banks:
            self.lab.note.setText("Assign audio to pads before exporting a kit.")
            return
        metadata = self.lab.studio.dialog("Kit details", [
            ("Kit name", "Beat Lab kit"), ("Creator", ""),
            ("Description", ""), ("Source attribution", ""), ("License", ""),
        ])
        if metadata is None:
            return
        filename = QFileDialog.getSaveFileName(self, "Export sample kit", "fusion-studio-kit.fskit",
                                                "Fusion Studio kit (*.fskit)")[0]
        if not filename:
            return
        kit = dict(zip(("name", "creator", "description", "source_attribution", "license"), metadata))
        patterns = self.export_patterns()
        arrangement = None
        if self.lab.pattern.get("song_arrangement", {}).get("blocks"):
            source = self.lab.pattern["song_arrangement"]
            arrangement = {key: source[key] for key in
                           ("version", "bars", "tracks", "blocks", "loop_start", "loop_end")}
            arrangement["blocks"] = [{key: block[key] for key in
                                       ("id", "slot", "track", "start_bar", "length_bars")}
                                      for block in source["blocks"]]
        self.lab.run_job(lambda: export_kit(filename, kit, banks, patterns, arrangement),
                         lambda result: self.lab.note.setText(f"Exported reusable kit: {result.name}"))

    def export_patterns(self):
        pattern = self.lab.pattern
        pads = {}
        for index, lane in enumerate(pattern.get("lanes", [])):
            bank, _, number = lane.get("pad_id", "").partition(":")
            if bank in "ABCDE" and number.isdigit() and 0 <= int(number) < 16:
                pads[index] = (bank, int(number))
        takes = {**pattern.get("takes", {}), pattern.get("active_take", "A"):
                 {"hits": pattern.get("hits", {}), "bars": pattern.get("bars", 1)}}
        patterns = []
        for slot in SLOTS:
            take = takes.get(slot)
            if not take:
                continue
            events = []
            for key, hit in take.get("hits", {}).items():
                lane, step = map(int, key.split(":"))
                if lane in pads:
                    bank, pad = pads[lane]
                    events.append({"pad": pad, "step": step,
                                   "velocity": float(hit.get("velocity", 1)),
                                   "reverse": bool(hit.get("reverse", False)),
                                   "bank": bank})
            if events:
                patterns.append({"name": f"{pattern.get('name', 'Pattern')} · {slot}",
                                 "bpm": pattern["bpm"], "bars": take["bars"],
                                 "bank": self.bank, "slot": slot, "events": events})
        return patterns

    def key_for(self, number):
        return self.lab.pattern.get("pad_keys", {}).get(str(number), KEYS[ORDER.index(number)])

    def pad_for(self, key):
        return next((number for number in ORDER if self.key_for(number) == key), None)

    def remap(self):
        initial = self.key_for(self.selected)
        entered, ok = QInputDialog.getText(self, "Pad key", "Letter or digit. Blank restores default.", text=initial)
        if not ok:
            return
        key = entered.strip().upper() or KEYS[ORDER.index(self.selected)]
        existing = self.pad_for(key)
        if len(key) != 1 or key not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" or existing not in (None, self.selected):
            self.lab.note.setText("Choose a single letter or digit that is not assigned to another pad.")
            return
        if key != initial:
            self.lab.remember()
            self.lab.pattern.setdefault("pad_keys", {})[str(self.selected)] = key
            self.refresh()

    def refresh(self):
        active = self.lab.pattern.get("active_take", "A")
        self.slots.blockSignals(True)
        self.slots.setCurrentText(active)
        self.slots.blockSignals(False)
        for number in ORDER:
            self.paint_pad(number)
        lane = self.pad(self.selected)
        self.caption.setText(f"Pad {self.selected+1:02}  {lane.get('name', 'Empty')}")
        self.update_kit_status()
        for name, (control, default) in self.params.items():
            control.blockSignals(True)
            control.setEnabled(bool(lane))
            value = lane.get(name, default)
            if isinstance(control, QCheckBox):
                control.setChecked(value)
            else:
                control.setValue(value)
            control.blockSignals(False)

    def update_kit_status(self):
        """Persistent status line: whether a kit is installed, and which bank
        and pattern are active. Distinct from self.caption, which only shows
        the currently selected pad."""
        metadata = self.lab.pattern.get("kit_metadata", {})
        imported = metadata.get("last_import")
        bank_name = metadata.get("banks", {}).get(self.bank)
        if imported:
            text = f"Kit: {imported.get('name', 'Untitled')}"
            if imported.get("creator"):
                text += f" by {imported['creator']}"
            text += f"  ·  Bank {self.bank}" + (f": {bank_name}" if bank_name else "")
            if self.kit_patterns:
                text += f"  ·  Pattern to load: {self.kit_pattern.currentText()}"
        elif any(self.lab.pattern.get("pad_banks", {}).values()):
            text = "Custom pads assigned (no kit imported yet)."
        else:
            text = "No kit installed. Use Import kit… to load pads, or Assign sample… to build your own."
        self.kit_status.setText(text)

    def paint_pad(self, number, key=None):
        lane = self.pad(number)
        button = self.pads[number]
        name = lane.get("name", NAMES[number] if self.bank == "A" else "Empty")
        key = key or self.key_for(number)
        button.setText(f"{number+1:02}   {key}\n{name}")
        button.setAccessibleName(f"Pad {number+1}, {name}, key {key}" + (", empty" if not lane else ""))
        base = lane.get("color", COLORS["ABCDE".index(self.bank) % len(COLORS)] if lane else "#272A33")
        if not QColor(base).isValid():
            base = "#272A33"
        playing = any(v[0] == number for v in self.voices)
        if playing:
            base = QColor(base).lighter(150).name()
        border = "#e4e5ec" if number == self.selected else "#101115"
        button.setStyleSheet(f"QPushButton {{background:{base};color:#fff;border:2px solid {border};"
                             "border-radius:6px;font-weight:700;padding:5px}"
                             "QPushButton:focus { border-color:#A38BFF; }")

    def select_pattern(self, name):
        pattern = self.lab.pattern
        old = pattern.get("active_take", "A")
        if name == old:
            return
        self.lab.stop_preview()
        self.lab.remember()
        takes = pattern.setdefault("takes", {})
        takes[old] = dict(hits=pattern["hits"], bars=pattern["bars"])
        incoming = takes.pop(name, dict(hits={}, bars=pattern["bars"]))
        pattern.update(incoming, active_take=name)
        self.lab.redraw()

    def amen_loop(self):
        if self.bank != "A" or not all(self.pad(i).get("source_bpm") == 140 for i in range(8, 16)):
            self.lab.note.setText("Import the four-bar, 140 BPM source into Bank A first.")
            return
        from beatlab import steps_per_bar
        lab = self.lab
        existing = {lane.get("pad_id") for lane in lab.pattern["lanes"]}
        missing = sum(f"A:{i}" not in existing for i in range(8, 16))
        if len(lab.pattern["lanes"])+missing > 48:
            lab.note.setText("Clear some instrument lanes before adding the Amen loop.")
            return
        lab.remember()
        lab.pattern["bars"] = max(4, lab.pattern["bars"])
        width = steps_per_bar(lab.pattern)
        for i in range(8):
            self.place(i+8, (i//2)*width+(i%2)*(width//2), remember=False)

    def clear(self):
        if self.lab.pattern["hits"]:
            self.lab.remember()
            self.lab.pattern["hits"] = {}
            self.lab.redraw()

    def sequence(self, pattern):
        from beatlab import steps_per_bar
        takes = {**pattern.get("takes", {}), pattern.get("active_take", "A"):
                 dict(hits=pattern["hits"], bars=pattern["bars"])}
        hits, bars = {}, 0
        width = steps_per_bar(pattern)
        for slot in SLOTS:
            take = takes.get(slot)
            if take and take["hits"]:
                for key, hit in take["hits"].items():
                    lane, step = map(int, key.split(":"))
                    hits[f"{lane}:{step+bars*width}"] = hit
                bars += take["bars"]
        if bars > 16:
            raise ValueError("Chained playback supports up to 16 bars total.")
        return {**pattern, "hits": hits, "bars": max(1, bars)}

    def change(self, key, value):
        old = self.pad(self.selected)
        if old and old.get(key) != value:
            lane = {**old, key: value}
            self.assign({str(self.selected): lane})

    def change_color(self):
        if self.pad(self.selected):
            color = QColorDialog.getColor(parent=self)
            if color.isValid():
                self.change("color", color.name())

    def assign(self, pads, amen=False, waveform=None):
        lab = self.lab
        lab.stop_preview()
        lab.remember()
        lab.pattern["active_bank"] = self.bank
        bank = lab.pattern.setdefault("pad_banks", {}).setdefault(self.bank, {})
        bank.update(pads)
        for i, lane in enumerate(lab.pattern["lanes"]):
            ident = lane.get("pad_id", "")
            prefix, _, number = ident.partition(":")
            if prefix == self.bank and number in pads:
                lab.pattern["lanes"][i] = {**pads[number], "pad_id": ident}
        if waveform:
            path, overview = waveform
            lab.pattern.setdefault("waveforms", {})[path] = overview
        if amen:
            if not lab.pattern["hits"] and not lab.pattern.get("takes"):
                lab.pattern.update(bpm=165, bars=4, swing=0, meter="4/4")
            self.quant.setCurrentText("1/16")
        lab.redraw()
        QTimer.singleShot(0, self.prepare)

    def trim(self):
        lane = self.pad(self.selected)
        if "path" not in lane:
            return
        start, ok = QInputDialog.getDouble(self, "Pad slice", "Start (seconds)", lane["start"], 0, 86400, 4)
        if not ok:
            return
        duration, ok = QInputDialog.getDouble(self, "Pad slice", "Length (seconds)", lane["duration"], .01, 4, 4)
        if ok:
            self.assign({str(self.selected): {**lane, "start": start, "duration": duration}})

    def dragEnterEvent(self, event):
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            if url.isLocalFile():
                self.import_path(url.toLocalFile(), False)
                event.acceptProposedAction()
                break

    def browse(self, amen):
        path = QFileDialog.getOpenFileName(self, "Choose your source WAV" if amen else "Choose a pad sample")[0]
        if path:
            if amen:
                self.banks.setCurrentIndex(0)
            self.import_path(path, amen)

    def browse_chops(self):
        path = QFileDialog.getOpenFileName(self, "Choose a break to split across 16 pads")[0]
        if path:
            self.import_path(path, False, chop=True)

    def import_path(self, path, amen, chop=False):
        from beatlab import analyze, chop as split
        if self.lab.studio.busy:
            return
        index = self.selected

        def work():
            media = analyze(str(Path(path).resolve()), cancel=self.lab.studio.cancel)
            duration = media["duration"]
            if amen:
                if abs(duration - 4*4*60/140) > .08:
                    raise ValueError("Expected a four-bar, 140 BPM source about 6.857 seconds long.")
                pads = amen_slices(media["path"])
                if duration < 6.857:
                    pads["15"]["duration"] = duration-pads["15"]["start"]
            elif chop:
                pads = {str(i): lane for i, lane in enumerate(split(media, 16, True))}
            else:
                pads = {str(index): dict(name=Path(path).stem[:24], path=media["path"], start=0,
                                         duration=min(4, duration))}
            peaks = np.asarray(media["peaks"])
            stride = max(1, (len(peaks)+159)//160)
            overview = np.maximum.reduceat(peaks, np.arange(0, len(peaks), stride))
            return pads, (media["path"], dict(duration=duration, peaks=overview.tolist()))

        self.lab.run_job(work, lambda result: self.assign(result[0], amen, result[1]))

    def prepare(self, play=None):
        from beatlab import PITCHED, RATE, pitched_tone, sample
        snapshot = {number: self.pad(number) for number in ORDER if self.pad(number)}
        bpm = self.lab.pattern["bpm"]
        key = self.lab.pattern.get("key", 0)
        state = (copy.deepcopy(snapshot), bpm, key)
        if state == self.cache_key:
            if play is not None:
                self.sound(play)
            return
        if self.lab.studio.busy or not snapshot:
            return

        def work():
            result = {}
            sources = read_pad_samples(snapshot)
            for number, lane in snapshot.items():
                voice = lane.get("voice")
                if voice in PITCHED:
                    tone = pitched_tone(voice, (36 if voice == "Bass" else 60)+key, RATE//3)
                    raw = np.repeat(tone[:, None], 2, axis=1)
                else:
                    try:
                        raw = sources[number] if number in sources else sample(lane)
                    except (OSError, ValueError, subprocess.SubprocessError):
                        continue
                result[number] = pad_pcm(lane, bpm, raw)
            return result

        # This job primes a whole bank; subsequent pad events only enqueue cached PCM.
        def ready(result):
            self.cache_key = state
            self.pcm = result
            if play is not None:
                self.sound(play)

        self.lab.run_job(work, ready)

    def trigger(self, number):
        self.selected = number
        self.refresh()
        self.lab.draw_waveform()
        lane = self.pad(number)
        if not lane:
            self.lab.note.setText("Assign a sample to this pad or select another bank.")
            return
        self.prepare(number)
        if self.origin is not None:
            from beatlab import steps_per_bar
            count = self.lab.pattern["bars"] * steps_per_bar(self.lab.pattern)
            position = self.record_seconds()*self.lab.pattern["bpm"]/15
            quantum = {"1/16": 1, "1/8": 2, "1/4": 4, "Off": 1}[self.quant.currentText()]
            free = self.quant.currentText() == "Off"
            step = int(position if free else round(position/quantum)*quantum) % count
            self.place(number, step, remember=False, timing=position-int(position) if free else 0)

    def place(self, number, step, remember=True, timing=0):
        lane = self.pad(number)
        if not lane:
            return
        lab = self.lab
        ident = f"{self.bank}:{number}"
        lanes = lab.pattern["lanes"]
        index = next((i for i, entry in enumerate(lanes) if entry.get("pad_id") == ident), None)
        if index is None and len(lanes) >= 48:
            lab.note.setText("All 48 instrument lanes are in use.")
            return
        if remember:
            lab.remember()
        if index is None:
            index = len(lanes)
            lanes.append({**lane, "pad_id": ident})
        lab.pattern["hits"][f"{index}:{step}"] = {"offset": timing} if timing else {}
        lab.redraw()

    def ensure_output(self):
        from transport import Output
        studio = self.lab.studio
        if studio.player:
            studio.stop()
        if not studio.output:
            studio.output = Output()
        return studio.output

    def sound(self, number):
        lane = self.pad(number)
        if number not in self.pcm:
            self.lab.note.setText("Sample unavailable. Reassign the source file.")
            return
        try:
            output = self.ensure_output()
        except RuntimeError as error:
            self.lab.note.setText(str(error))
            return
        if lane.get("choke"):
            self.voices = [v for v in self.voices if not v[3]]
        self.voices = (self.voices + [[number, self.pcm[number], 0, lane.get("choke", False),
                                      lane.get("loop", False)]])[-16:]
        output.pause(False)
        self.pump()
        self.timer.start()
        self.paint_pad(number)

    def release(self, number):
        self.voices = [v for v in self.voices if v[0] != number]

    def record_seconds(self):
        from beatlab import RATE
        if self.backing is None:
            return time.monotonic()-self.origin
        return max(0, self.backing_frames-self.lab.studio.output.queued()//4)/RATE

    def start_record(self, enabled):
        if not enabled:
            self.origin = None
            self.backing = None
            return
        self.lab.stop_preview(reset_record=False)

        def start(backing=None):
            try:
                self.ensure_output().pause(False)
            except RuntimeError as error:
                self.lab.note.setText(str(error))
                self.record.setChecked(False)
                return
            self.lab.remember()
            if not self.overdub.isChecked():
                self.lab.pattern["hits"] = {}
                self.lab.redraw()
            self.backing = backing
            self.backing_frames = 0
            self.origin = time.monotonic()
            self.last_tick = -1
            self.pump()
            self.timer.start()
            QTimer.singleShot(0, self.prepare)

        if self.overdub.isChecked() and self.lab.pattern["hits"]:
            from beatlab import render
            pattern = copy.deepcopy(self.lab.pattern)

            def work():
                with tempfile.TemporaryDirectory() as directory:
                    target = Path(directory) / "overdub.wav"
                    render(pattern, target, self.lab.studio.cancel)
                    with wave.open(str(target), "rb") as wav:
                        return np.frombuffer(wav.readframes(wav.getnframes()), "<i2").reshape(-1, 2)

            self.lab.run_job(work, start)
        else:
            start()

    def stop(self, reset_record=True):
        if reset_record:
            self.record.setChecked(False)
            self.origin = None
            self.backing = None
        if self.timer.isActive() and self.lab.studio.output and not self.lab.studio.player:
            self.lab.studio.output.clear()
        self.timer.stop()
        self.voices.clear()
        self.progress.setValue(0)
        self.refresh()

    def pump(self):
        from beatlab import RATE, meter, steps_per_bar
        studio = self.lab.studio
        if studio.player:
            self.progress.setValue(min(100, round(studio.player.position()*100/
                max(.01, self.lab.pattern["bars"]*steps_per_bar(self.lab.pattern)*15/self.lab.pattern["bpm"]))))
            return
        output = studio.output
        if not output:
            self.timer.stop()
            return
        if self.origin is not None:
            step = int(self.record_seconds()*self.lab.pattern["bpm"]/15)
            count = steps_per_bar(self.lab.pattern)*self.lab.pattern["bars"]
            self.progress.setValue((step % count)*100//count)
            _, division = meter(self.lab.pattern)
            tick = step//division
            if self.lab.metronome.isChecked() and tick != self.last_tick:
                t = np.arange(RATE//60)/RATE
                click = .16*np.sin(2*np.pi*1250*t)*np.exp(-200*t)
                self.voices.append([-1, np.repeat(click[:, None], 2, axis=1), 0, False, False])
            self.last_tick = tick
        if (self.voices or self.backing is not None) and output.queued() < 512*4:
            frames = 512
            mix = np.zeros((frames, 2), np.float32)
            if self.backing is not None:
                indices = (self.backing_frames+np.arange(frames)) % len(self.backing)
                mix += self.backing[indices] / 32768
                self.backing_frames += frames
            active = []
            for voice in self.voices:
                number, pcm, offset, _, looping = voice
                available = min(frames, len(pcm)-offset)
                mix[:available] += pcm[offset:offset+available]
                voice[2] += available
                if voice[2] < len(pcm) or looping:
                    if voice[2] >= len(pcm):
                        voice[2] = 0
                    active.append(voice)
                elif number >= 0:
                    QTimer.singleShot(15, lambda n=number: self.paint_pad(n))
            self.voices = active
            output.write((np.clip(mix, -.98, .98)*32767).astype("<i2").tobytes())
        elif not self.voices and self.origin is None:
            self.timer.stop()
