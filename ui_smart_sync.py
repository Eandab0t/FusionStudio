"""Reviewable constant-tempo proposals from existing analysis."""
import copy

import numpy as np
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from engine import align, anchor, rhythm


def local_tempos(media):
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


def make_proposal(item, media, reference, reference_map=None):
    target = reference["bpm"] * reference["speed"]
    source = item["bpm"]
    if not target or not source or "Reverse" in item["fx"] or item.get("sample"):
        return None, "Review source BPM and use a forward, non-looping clip."
    observations = local_tempos(media)
    fit = lambda bpm, expected: min((bpm/2, bpm, bpm*2), key=lambda n: abs(n-expected))
    first, last = item["src"], item["src"] + item["length"]
    local = [fit(bpm, source) for t, bpm, _, _ in observations if t < last and t + 12 > first]
    if not local:
        return None, "No reliable local pulse."
    reference_map = reference_map or []
    if any(abs(fit(bpm, reference["bpm"])/reference["bpm"] - 1) > .035
           for _, bpm, _, _ in reference_map):
        return None, "Reference shows tempo drift. Review its grid manually."
    if max(abs(bpm/source - 1) for bpm in local) > .035:
        shown = ", ".join(f"{bpm:.1f}" for bpm in local[:10])
        return None, f"Possible tempo drift ({shown} BPM). Review manually."
    interpreted = fit(source, target / item["speed"])
    speed = target / interpreted
    if not .8 <= speed <= 1.25:
        return None, "Large stretch. Confirm tempo or use manual alignment."
    draft = dict(item, speed=speed, bpm=interpreted, lock=True, sync=False)
    align(draft, target, anchor(reference))
    return draft, f"{interpreted:.1f} BPM · {speed:.4f}× · {(draft['start']-item['start'])*1000:+.0f} ms"


class SmartSync(QDialog):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio, self.session = studio, studio.session
        self.snapshot = copy.deepcopy(studio.d["clips"])
        self.selected = set(studio.sel)
        self.proposals = []
        self.setWindowTitle("Smart Sync")
        self.setObjectName("smartSync")
        self.resize(740, 420)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.reference = QComboBox()
        for item in self.snapshot:
            if item["bpm"] and "Reverse" not in item["fx"] and not item.get("sample"):
                title = studio.media.get(item["path"], {}).get("title", f"Lane {item['lane']+1}")
                self.reference.addItem(f"{title} · Lane {item['lane']+1}", item["id"])
        index = self.reference.findData(studio.d.get("back"))
        if index >= 0:
            self.reference.setCurrentIndex(index)
        self.scope = QComboBox()
        self.scope.addItems(["Analyze only", "Synchronize selected", "Synchronize project"])
        form.addRow("Reference", self.reference)
        form.addRow("Scope", self.scope)
        layout.addLayout(form)
        self.status = QLabel("Estimates use cached waveform envelopes. Stereo layers cannot be repaired independently.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Clip", "Review"])
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        actions = QHBoxLayout()
        self.analyze_button = QPushButton("Analyze")
        self.analyze_button.clicked.connect(self.analyze)
        actions.addWidget(self.analyze_button)
        self.apply_button = QPushButton("Apply checked proposals")
        self.apply_button.clicked.connect(self.apply)
        self.apply_button.setEnabled(False)
        actions.addWidget(self.apply_button)
        layout.addLayout(actions)
        self.scope.currentIndexChanged.connect(self.invalidate)
        self.reference.currentIndexChanged.connect(self.invalidate)

    def invalidate(self):
        self.proposals = []
        self.table.setRowCount(0)
        self.apply_button.setEnabled(False)

    def analyze(self):
        if self.studio.busy or not self.reference.currentData():
            self.status.setText("Choose a reference with a steady pulse and wait for active jobs.")
            return
        self.invalidate()
        scope = self.scope.currentIndex()
        ref = next(item for item in self.snapshot if item["id"] == self.reference.currentData())
        items = [item for item in self.snapshot if item is not ref and
                 (scope != 1 or item["id"] in self.selected)]
        media = {item["path"]: self.studio.media.get(item["path"], {}) for item in [ref, *items]}
        self.analyze_button.setEnabled(False)
        self.scope.setEnabled(False)
        self.reference.setEnabled(False)

        def work():
            ref_map = local_tempos(media[ref["path"]])
            return [(item, *make_proposal(item, media[item["path"]], ref, ref_map)) for item in items]

        def complete(rows):
            self.analyze_button.setEnabled(True)
            self.scope.setEnabled(True)
            self.reference.setEnabled(True)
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
            self.apply_button.setEnabled(bool(scope and any(row[1] for row in rows)))
            self.status.setText("Check the proposals you want to apply. Flagged drift requires manual review.")

        self.studio.job(work, complete)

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
