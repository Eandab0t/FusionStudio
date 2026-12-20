"""Opt-in local audio catalog with user-supplied provenance."""
import json
from datetime import date
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog, QFileDialog, QLineEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QLabel, QComboBox, QHBoxLayout, QPushButton, QMessageBox,
)
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtCore import QUrl
from engine import analyze, atomic, fingerprint, clip

INDEX = Path.home() / ".local/share/fusion-studio/prefabs.json"
FILTER = "Audio (*.wav *.mp3 *.flac *.ogg *.m4a *.aiff *.aif *.opus)"

# Link out only: the app never fetches or redistributes these recordings.
SOURCES = (
    {"name": "Bauchamp · 130 old drum break", "creator": "Bauchamp",
     "license": "CC0 1.0", "source": "https://freemusicarchive.org/music/Bauchamp/Loop_Mania_Sampler_Pack/130_old_drum_break",
     "terms": "CC0 1.0 Universal public-domain dedication. Attribution is optional; do not claim authorship. Confirm the source page before use.",
     "prefill": ("Bauchamp", "CC0 1.0 Universal — attribution optional; do not claim authorship", "https://freemusicarchive.org/music/Bauchamp/Loop_Mania_Sampler_Pack/130_old_drum_break")},
    {"name": "SampleRadar · free sample packs", "creator": "MusicRadar / SampleRadar (pack creator varies)",
     "license": "Royalty-free sample terms (pack-specific)",
     "source": "https://www.musicradar.com/news/tech/free-music-samples-royalty-free-loops-hits-and-multis-to-download-sampleradar",
     "terms": "MusicRadar describes its SampleRadar packs as royalty-free for music use and prohibits redistributing the samples themselves. Check the individual pack page before use.",
     "prefill": ("MusicRadar / SampleRadar (verify pack creator)", "Royalty-free per SampleRadar pack terms; do not redistribute sample files; verify this pack's terms", "https://www.musicradar.com/news/tech/free-music-samples-royalty-free-loops-hits-and-multis-to-download-sampleradar")},
    {"name": "99Sounds · Music Loops", "creator": "Monosounds / 99Sounds",
     "license": "99Sounds royalty-free license", "source": "https://99sounds.org/music-loops/",
     "license_url": "https://99sounds.org/license/",
     "terms": "Free for personal and commercial music projects under 99Sounds terms. Do not sell or redistribute the audio files as a standalone library. Credit is optional. Review the current license.",
     "prefill": ("Monosounds / 99Sounds", "99Sounds royalty-free license — no standalone sample redistribution; attribution optional", "https://99sounds.org/music-loops/")},
    {"name": "Freesound · background music loop 68bpm 220928 nr3", "creator": "gis_sweden (includes source sound by timouse)",
     "license": "CC BY-NC 4.0", "source": "https://freesound.org/people/gis_sweden/sounds/651810/",
     "warning": "CC BY-NC 4.0: NON-COMMERCIAL ONLY. This may not fit commercial music, paid client work, or monetized releases. Confirm permissions before using.",
     "terms": "Credit gis_sweden and timouse; follow the original sound page and CC BY-NC 4.0 terms.",
     "prefill": ("gis_sweden and timouse", "CC BY-NC 4.0 — NON-COMMERCIAL ONLY; credit both creators and link the source/license", "https://freesound.org/people/gis_sweden/sounds/651810/")},
)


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
        self.resize(780, 500)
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
        source_row = QHBoxLayout()
        self.source_picker = QComboBox()
        self.source_picker.setObjectName("prefabSourcePicker")
        for source in SOURCES:
            self.source_picker.addItem(source["name"])
        self.source_picker.currentIndexChanged.connect(self.show_source)
        source_row.addWidget(self.source_picker, 1)
        self.open_source_button = QPushButton("Open source page")
        self.open_source_button.setObjectName("prefabOpenSource")
        self.open_source_button.clicked.connect(self.open_source)
        source_row.addWidget(self.open_source_button)
        self.import_source_button = QPushButton("Import from source…")
        self.import_source_button.setObjectName("prefabImportSource")
        self.import_source_button.clicked.connect(lambda: self.add(SOURCES[self.source_picker.currentIndex()]))
        source_row.addWidget(self.import_source_button)
        layout.addLayout(source_row)
        self.source_terms = QLabel()
        self.source_terms.setObjectName("prefabSourceTerms")
        self.source_terms.setWordWrap(True)
        self.source_terms.setTextFormat(Qt.PlainText)
        layout.addWidget(self.source_terms)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Name", "BPM", "Key", "Creator", "License"])
        layout.addWidget(self.tree)
        commands = [button("Import local audio…", self.add), button("Preview", self.preview),
                    button("Add to timeline" if sampler is None else "Assign to selected pad", self.place),
                    button("Export attribution…", self.attribution), button("Close", self.accept)]
        layout.addWidget(row(*commands))
        self.refresh()
        self.show_source(0)

    def show_source(self, index):
        source = SOURCES[index]
        text = f"{source['license']} · {source['terms']}"
        if source.get("license_url"):
            text += " License: " + source["license_url"]
        if source.get("warning"):
            self.source_terms.setStyleSheet("color: #ffc15a")
            text = "⚠ " + source["warning"] + "\n" + text
        else:
            self.source_terms.setStyleSheet("")
        self.source_terms.setText(text)

    def open_source(self):
        source = SOURCES[self.source_picker.currentIndex()]
        QDesktopServices.openUrl(QUrl(source["source"]))
        if source.get("license_url"):
            QDesktopServices.openUrl(QUrl(source["license_url"]))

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

    def add(self, source=None):
        if source and source.get("warning"):
            answer = QMessageBox.warning(
                self, "Non-commercial license", source["warning"],
                QMessageBox.Ok | QMessageBox.Cancel, QMessageBox.Cancel,
            )
            if answer != QMessageBox.Ok:
                return
        paths = QFileDialog.getOpenFileNames(self, "Choose authorized audio files", "", FILTER)[0]
        if not paths:
            return
        prefill = source.get("prefill", ("", "", "")) if source else ("", "", "")
        fields = self.studio.dialog("Asset provenance", [
            ("Creator", prefill[0]), ("License and credit requirements", prefill[1]), ("Source URL (optional)", prefill[2]),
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
