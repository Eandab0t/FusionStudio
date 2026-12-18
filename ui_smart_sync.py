"""Reviewable, non-destructive whole-song synchronization proposals."""
import copy
import math
import statistics

import numpy as np
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from engine import KEYS, NOTES, align, anchor, harmony, rhythm


def local_tempos(media):
    """Estimate pulse in overlapping 12 s windows across cached full-track peaks."""
    peaks = np.asarray(media.get("peaks", []), dtype=float)
    duration = media.get("duration", 0)
    if len(peaks) < 150 or duration < 6:
        return []
    result = []
    for start in range(0, int(duration), 12):
        stop = min(start + 12, duration)
        if stop - start < 6:
            break
        times = np.arange(start, stop, .01)
        envelope = np.interp(times * len(peaks) / duration, np.arange(len(peaks)), peaks)
        bpm, phase, confidence = rhythm(envelope)
        if bpm and confidence >= .25:
            result.append((start, bpm, phase, confidence))
    return result


def transpose_key(key, semitones):
    """Transpose a detected/manual key by semitones, retaining its mode."""
    if key not in NOTES:
        return "?"
    minor = key.endswith("m")
    tonic = key[:-1] if minor else key
    return KEYS[(KEYS.index(tonic) + round(semitones)) % 12] + ("m" if minor else "")


def effective_pitch(item):
    """Pitch heard now, including tempo-induced pitch when pitch lock is off."""
    value = float(item.get("pitch", 0))
    if not item.get("lock", True) and item.get("speed", 1) > 0:
        value += 12 * math.log2(item["speed"])
    return value


def _key_shift(source_key, target_key, source_pitch, target_pitch, mode):
    source = transpose_key(source_key, source_pitch)
    target = transpose_key(target_key, target_pitch)
    if "?" in (source, target):
        return None, source, target, "Key estimate unavailable; set keys manually to review."
    if mode == "Exact key":
        if source.endswith("m") != target.endswith("m"):
            return None, source, target, "Major/minor differ; pitch shift alone cannot match the mode."
        source_tonic = source[:-1] if source.endswith("m") else source
        target_tonic = target[:-1] if target.endswith("m") else target
        whole = (KEYS.index(target_tonic) - KEYS.index(source_tonic) + 6) % 12 - 6
        delta = whole + (target_pitch - round(target_pitch)) - (source_pitch - round(source_pitch))
        if abs(delta) > 3:
            return None, source, target, f"Exact key needs {delta:+.2f} st; review the large shift manually."
        return float(delta), source, target, "Exact tonic and mode"

    candidates = []
    for delta in range(-3, 4):
        shifted = transpose_key(source, delta)
        if harmony(shifted, target)[0] == 0:
            candidates.append(delta)
    if not candidates:
        return None, source, target, "No compatible key within ±3 st; review manually."
    whole = min(candidates, key=lambda n: (abs(n), n))
    delta = whole + (target_pitch - round(target_pitch)) - (source_pitch - round(source_pitch))
    shifted = transpose_key(source, whole)
    return float(delta), shifted, target, "Closest Camelot-compatible key"


def make_proposal(item, media, reference, reference_map=None, *, beat=True,
                  pitch=False, pitch_mode="Compatible key", alignment=4):
    """Build a patch for one clip; unsupported drift and uncertain data are review-only."""
    if "Reverse" in item.get("fx", ()) or item.get("sample"):
        return None, "Review source: reverse or looped clips are not auto-synchronized."
    if not beat and not pitch:
        return None, "Choose Beat Sync, Pitch Sync or both."

    patch = {}
    notes = []
    if beat:
        target = reference.get("bpm", 0) * reference.get("speed", 1)
        source = item.get("bpm", 0)
        if not target or not source:
            return None, "Review source BPM and reference tempo."
        observations = local_tempos(media)
        fit = lambda bpm, expected: min((bpm / 2, bpm, bpm * 2), key=lambda n: abs(n - expected))
        first, last = item["src"], item["src"] + item["length"]
        local = [(t, fit(bpm, source), confidence) for t, bpm, _, confidence in observations
                 if t < last and t + 12 > first]
        if not local:
            return None, "No reliable full-song pulse estimate; review beat grid manually."
        reference_map = reference_map or []
        ref_local = [fit(bpm, reference["bpm"]) for _, bpm, _, _ in reference_map]
        if ref_local and max(abs(bpm / reference["bpm"] - 1) for bpm in ref_local) > .035:
            return None, "Reference shows possible tempo drift. Add/check its grid manually."
        local_bpms = [bpm for _, bpm, _ in local]
        if max(abs(bpm / source - 1) for bpm in local_bpms) > .035:
            shown = ", ".join(f"{bpm:.1f}" for bpm in local_bpms[:8])
            return None, f"Possible full-song tempo drift ({shown} BPM); dynamic warp is review-only."
        interpreted = fit(source, target / item.get("speed", 1))
        speed = target / interpreted
        if not .8 <= speed <= 1.25:
            return None, "Large stretch; confirm half/double-time or use manual correction."
        patch.update(bpm=interpreted, speed=speed, lock=True, sync=False)
        draft = dict(item, **patch)
        # Preserve audible pitch when locking a previously unlocked clip.
        patch["pitch"] = effective_pitch(item)
        draft["pitch"] = patch["pitch"]
        align(draft, target, anchor(reference), max(1, int(alignment)))
        patch["start"] = draft["start"]
        notes.append(
            f"{source:.1f}→{interpreted:.1f} BPM · {speed:.4f}× · "
            f"{(draft['start']-item['start'])*1000:+.0f} ms · "
            f"pulse {statistics.mean(c for _, _, c in local):.2f}"
        )

    if pitch:
        delta, source_key, target_key, key_note = _key_shift(
            item.get("key", "?"), reference.get("key", "?"),
            effective_pitch(item), effective_pitch(reference), pitch_mode,
        )
        if delta is None:
            # Do not discard a valid beat proposal because key matching is uncertain.
            if not patch:
                return None, key_note
            notes.append(key_note)
        else:
            new_pitch = effective_pitch(item) + delta
            if abs(new_pitch) > 24:
                if not patch:
                    return None, "Proposed pitch exceeds ±24 st; adjust manually."
                notes.append("Pitch exceeds ±24 st; key correction omitted.")
            else:
                patch.update(pitch=new_pitch, lock=True)
                score = media.get("key_confidence")
                confidence = (f" · key heuristic {score:.0%} (not calibrated)"
                              if score is not None else " · key confidence unavailable")
                notes.append(
                    f"{source_key}→{target_key} · pitch {effective_pitch(item):+.2f}→"
                    f"{new_pitch:+.2f} st ({delta:+.2f}) · {key_note}{confidence}"
                )

    if not patch:
        return None, " | ".join(notes)
    draft = dict(item)
    draft.update(patch)
    return draft, " | ".join(notes)


class SmartSync(QDialog):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio, self.session = studio, studio.session
        self.snapshot = copy.deepcopy(studio.d["clips"])
        self.selected = set(studio.sel)
        self.proposals = []
        self.setWindowTitle("Smart Sync · Song Sync")
        self.setObjectName("smartSync")
        self.resize(980, 520)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.reference = QComboBox()
        for item in self.snapshot:
            if ((item.get("bpm") or item.get("key") not in (None, "?"))
                    and "Reverse" not in item.get("fx", ()) and not item.get("sample")):
                title = studio.media.get(item["path"], {}).get("title", f"Lane {item['lane']+1}")
                self.reference.addItem(f"{title} · Lane {item['lane']+1}", item["id"])
        index = self.reference.findData(studio.d.get("back"))
        if index >= 0:
            self.reference.setCurrentIndex(index)
        self.scope = QComboBox()
        self.scope.addItems(["Analyze only", "Synchronize selected", "Synchronize project"])
        self.beat_sync = QCheckBox("Beat Sync")
        self.beat_sync.setChecked(True)
        self.pitch_sync = QCheckBox("Pitch Sync")
        self.pitch_mode = QComboBox()
        self.pitch_mode.addItems(["Compatible key", "Exact key"])
        self.grid = QComboBox()
        self.grid.addItem("Nearest beat", 1)
        self.grid.addItem("4-beat grid (source downbeat assumed)", 4)
        self.grid.addItem("4-bar phrase grid", 16)
        form.addRow("Reference (unchanged)", self.reference)
        form.addRow("Scope", self.scope)
        modes = QHBoxLayout()
        modes.addWidget(self.beat_sync)
        modes.addWidget(self.pitch_sync)
        modes.addWidget(QLabel("Pitch target"))
        modes.addWidget(self.pitch_mode)
        modes.addWidget(QLabel("Beat alignment"))
        modes.addWidget(self.grid)
        modes.addStretch()
        layout.addLayout(form)
        layout.addLayout(modes)
        self.status = QLabel(
            "Song Sync analyzes the selected clips across their full cached duration. "
            "Corrections stay reversible; uncertain drift and key estimates are flagged."
        )
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Clip", "Proposed correction", "Review", "Compare"])
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        actions = QHBoxLayout()
        self.analyze_button = QPushButton("Analyze entire selection")
        self.analyze_button.clicked.connect(self.analyze)
        actions.addWidget(self.analyze_button)
        self.apply_button = QPushButton("Apply checked proposals")
        self.apply_button.clicked.connect(self.apply)
        self.apply_button.setEnabled(False)
        actions.addWidget(self.apply_button)
        layout.addLayout(actions)
        for control in (self.scope, self.reference, self.beat_sync, self.pitch_sync,
                        self.pitch_mode, self.grid):
            if isinstance(control, QComboBox):
                control.currentIndexChanged.connect(self.invalidate)
            else:
                control.toggled.connect(self.invalidate)

    def invalidate(self, *_):
        self.proposals = []
        self.table.setRowCount(0)
        self.apply_button.setEnabled(False)

    def analyze(self):
        if self.studio.busy or not self.reference.currentData():
            self.status.setText("Choose a reference and wait for active audio jobs to finish.")
            return
        if not (self.beat_sync.isChecked() or self.pitch_sync.isChecked()):
            self.status.setText("Choose Beat Sync, Pitch Sync or both.")
            return
        self.invalidate()
        scope = self.scope.currentIndex()
        ref = next(item for item in self.snapshot if item["id"] == self.reference.currentData())
        items = [item for item in self.snapshot if item is not ref and
                 (scope != 1 or item["id"] in self.selected)]
        media = {item["path"]: self.studio.media.get(item["path"], {}) for item in [ref, *items]}
        beat, pitch = self.beat_sync.isChecked(), self.pitch_sync.isChecked()
        pitch_mode, alignment = self.pitch_mode.currentText(), self.grid.currentData()
        self.analyze_button.setEnabled(False)
        for control in (self.scope, self.reference, self.beat_sync, self.pitch_sync,
                        self.pitch_mode, self.grid):
            control.setEnabled(False)

        def work():
            ref_map = local_tempos(media[ref["path"]]) if beat else []
            rows = []
            for item in items:
                proposal, description = make_proposal(
                    item, media[item["path"]], ref, ref_map,
                    beat=beat, pitch=pitch,
                    pitch_mode=pitch_mode, alignment=alignment,
                )
                rows.append((item, proposal, description))
            return rows

        def complete(rows):
            self.analyze_button.setEnabled(True)
            for control in (self.scope, self.reference, self.beat_sync, self.pitch_sync,
                            self.pitch_mode, self.grid):
                control.setEnabled(True)
            self.table.setRowCount(len(rows))
            self.proposals = rows
            for i, (item, proposal, description) in enumerate(rows):
                title = media[item["path"]].get("title", f"Lane {item['lane']+1}")
                cell = QTableWidgetItem(title)
                cell.setFlags(Qt.ItemIsEnabled)
                if proposal and scope:
                    cell.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                    cell.setCheckState(Qt.Unchecked)
                self.table.setItem(i, 0, cell)
                result = QTableWidgetItem(description)
                result.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                self.table.setItem(i, 1, result)
                review = "Ready to review" if proposal else "Manual review required"
                status = QTableWidgetItem(review)
                status.setFlags(Qt.ItemIsEnabled)
                self.table.setItem(i, 2, status)
                if proposal:
                    compare = QPushButton("Audition before / after")
                    compare.clicked.connect(lambda _=False, row=i: self.compare(row))
                    self.table.setCellWidget(i, 3, compare)
            self.apply_button.setEnabled(bool(scope and any(row[1] for row in rows)))
            self.status.setText(
                f"Reviewed {len(rows)} clip(s) against the unchanged reference. "
                "Check proposals to apply. Tempo drift uses manual review; automatic variable-tempo warping is not enabled."
            )

        self.studio.job(work, complete)

    def compare(self, row):
        item, proposal, _ = self.proposals[row]
        if not proposal:
            return
        reference = next(c for c in self.snapshot if c["id"] == self.reference.currentData())
        from ui_alignment import Alignment
        dialog = Alignment(self.studio, reference, item, proposal)
        dialog.exec_()

    def reject(self):
        if self.analyze_button.isEnabled():
            super().reject()

    def apply(self):
        if self.studio.session != self.session or self.studio.d["clips"] != self.snapshot:
            self.status.setText("Project changed. Reopen Smart Sync to review fresh proposals.")
            return
        selected = {item["id"]: proposal for i, (item, proposal, _) in enumerate(self.proposals)
                    if proposal and self.table.item(i, 0).checkState() == Qt.Checked}
        if selected:
            self.studio.edit(lambda: [item.update(selected[item["id"]])
                                      for item in self.studio.d["clips"] if item["id"] in selected])
            self.accept()


def show_smart_sync(studio):
    if not studio.addonEnabled("smartsync"):
        studio.showTools()
        return
    if dialog := studio.findChild(QDialog, "smartSync"):
        dialog.raise_()
        return
    dialog = SmartSync(studio)
    dialog.setAttribute(Qt.WA_DeleteOnClose)
    dialog.show()
