"""Opt-in local audio catalog with user-supplied provenance."""
import json
from datetime import date
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog, QFileDialog, QLineEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)
from engine import analyze, atomic, fingerprint, clip

INDEX = Path.home() / ".local/share/fusion-studio/prefabs.json"
FILTER = "Audio (*.wav *.mp3 *.flac *.ogg *.m4a *.aiff *.aif *.opus)"


def collect(paths, creator, license_name, source, cancel):
    records = []
    for filename in paths:
        if cancel.is_set():
            break
        path = Path(filename).resolve()
        media = analyze(path, cancel=cancel)
        records.append(dict(path=str(path), filename=path.name, creator=creator,
                            license=license_name, source=source, date=date.today().isoformat(),
                            hash=fingerprint(path), bpm=media["bpm"], key=media["key"]))
    return records


class Prefabs(QDialog):
    def __init__(self, studio, button, row, sampler=None):
        super().__init__(sampler.lab if sampler else studio)
        self.studio = studio
        self.sampler = sampler
        self.setWindowTitle("Prefabs · local library")
        self.resize(760, 435)
        self.records = {}
        if INDEX.is_file():
            try:
                self.records = json.loads(INDEX.read_text())
                if not isinstance(self.records, dict):
                    raise ValueError("Unexpected prefab index")
            except (OSError, ValueError):
                raise ValueError("Prefab index could not be read. Keep a copy before repairing it.")
        layout = QVBoxLayout(self)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Search names, creators, licenses, BPM or key")
        self.query.textChanged.connect(self.refresh)
        layout.addWidget(self.query)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Name", "BPM", "Key", "Creator", "License"])
        layout.addWidget(self.tree)
        commands = [button("Import local audio…", self.add), button("Preview", self.preview),
                    button("Add to timeline" if sampler is None else "Assign to selected pad", self.place),
                    button("Export attribution…", self.attribution), button("Close", self.accept)]
        layout.addWidget(row(*commands))
        self.refresh()

    def refresh(self):
        self.tree.clear()
        query = self.query.text().casefold()
        for digest, rec in sorted(self.records.items(), key=lambda item: item[1]["filename"].casefold()):
            columns = [rec["filename"], str(rec["bpm"] or "—"), rec["key"], rec["creator"], rec["license"]]
            if query in " ".join(columns).casefold():
                item = QTreeWidgetItem(columns)
                item.setData(0, Qt.UserRole, digest)
                self.tree.addTopLevelItem(item)
        self.tree.resizeColumnToContents(0)

    def add(self):
        if self.studio.busy:
            self.studio.msg.setText("Finish the active job before importing.")
            return
        paths = QFileDialog.getOpenFileNames(self, "Choose authorized audio files", "", FILTER)[0]
        if not paths:
            return
        fields = self.studio.dialog("Asset provenance", [
            ("Creator", ""), ("License and credit requirements", ""), ("Source URL (optional)", ""),
        ])
        if fields is None:
            return
        creator, license_name, source = fields

        def complete(records):
            for record in records:
                existing = self.records.get(record["hash"])
                if not existing or not Path(existing["path"]).is_file():
                    self.records[record["hash"]] = record
            INDEX.parent.mkdir(parents=True, exist_ok=True)
            atomic(INDEX, self.records)
            self.refresh()

        self.studio.job(lambda: collect(paths, creator, license_name, source, self.studio.cancel),
                        complete, True)

    def selected(self):
        item = self.tree.currentItem()
        if not item:
            raise ValueError("Select an asset first.")
        rec = self.records[item.data(0, Qt.UserRole)]
        if not Path(rec["path"]).is_file():
            raise ValueError("The original file moved. Import the same file from its new location.")
        return rec

    def preview(self):
        studio = self.studio
        if studio.busy:
            return
        rec = self.selected()
        if self.sampler:
            self.sampler.lab.stop_preview()
        def complete(media):
            studio.stop()
            studio.loop.setChecked(False)
            studio.launch([clip(media, 0)], until=min(15, media["duration"]))
        studio.job(lambda: analyze(rec["path"], cancel=studio.cancel), complete, True)

    def place(self):
        rec = self.selected()
        if self.studio.busy:
            return
        self.accept()
        if self.sampler:
            self.sampler.import_path(rec["path"], False)
        else:
            self.studio.add([rec["path"]], t=self.studio.posn)

    def attribution(self):
        filename = QFileDialog.getSaveFileName(self, "Export catalog attribution", "prefab-credits.json",
                                               "JSON (*.json)")[0]
        if filename:
            atomic(filename, [{key: value for key, value in record.items() if key != "path"}
                              for record in self.records.values()])
