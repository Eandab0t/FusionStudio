"""Native Qt album export planner for selected arrangement ranges."""
from pathlib import Path
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
    QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from album_tools import validate_sections


class AlbumMaker(QDialog):
    def __init__(self, total, selected=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Album Maker • render an ordered release")
        self.setMinimumSize(650, 480)
        self.total = max(.001, float(total))
        self.selected = selected or []
        outer = QVBoxLayout(self)
        intro = QLabel("Define musical sections from the current arrangement. Source audio stays untouched.")
        intro.setWordWrap(True)
        outer.addWidget(intro)

        form = QFormLayout()
        self.album = QLineEdit("Fusion Studio Album")
        self.artist = QLineEdit()
        self.folder = QLineEdit(str(Path.home() / "Music"))
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.choose_folder)
        folder_row = QWidget()
        folder_layout = QHBoxLayout(folder_row)
        folder_layout.setContentsMargins(0, 0, 0, 0)
        folder_layout.addWidget(self.folder, 1)
        folder_layout.addWidget(browse)
        form.addRow("Album title", self.album)
        form.addRow("Album artist", self.artist)
        form.addRow("Output folder", folder_row)
        outer.addLayout(form)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Track title", "From (s)", "To (s)"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        outer.addWidget(self.table, 1)
        controls = QHBoxLayout()
        for label, fn in (("Add range", self.add_range), ("Add selected clip", self.add_selected),
                          ("Move up", lambda: self.move(-1)), ("Move down", lambda: self.move(1)),
                          ("Remove", self.remove)):
            button = QPushButton(label)
            button.clicked.connect(fn)
            controls.addWidget(button)
        outer.addLayout(controls)
        options = QHBoxLayout()
        self.tracks = QCheckBox("Export separate ordered tracks")
        self.tracks.setChecked(True)
        self.continuous = QCheckBox("Also render continuous master")
        self.continuous.setChecked(True)
        self.format = QComboBox()
        self.format.addItems(["wav", "mp3", "flac"])
        self.rate = QComboBox()
        self.rate.addItems(["44100", "48000"])
        self.bitrate = QComboBox()
        self.bitrate.addItems(["320", "192", "128"])
        self.format.currentTextChanged.connect(lambda value: self.bitrate.setEnabled(value == "mp3"))
        self.bitrate.setEnabled(False)
        options.addWidget(self.tracks)
        options.addWidget(self.continuous)
        options.addWidget(QLabel("Format"))
        options.addWidget(self.format)
        options.addWidget(QLabel("Hz"))
        options.addWidget(self.rate)
        options.addWidget(QLabel("MP3 kb/s"))
        options.addWidget(self.bitrate)
        outer.addLayout(options)
        self.note = QLabel("Continuous master follows the ordered sections; separate tracks include title, artist, album and track tags.")
        self.note.setWordWrap(True)
        outer.addWidget(self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Render album")
        buttons.accepted.connect(self.accept_plan)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        if self.selected:
            for clip in sorted(self.selected, key=lambda item: item["start"]):
                title = str(clip.get("title") or Path(clip["path"]).stem)
                self.add_range(title, clip["start"],
                               clip["start"] + clip["length"] / clip["speed"])
        else:
            self.add_range("Album section 1", 0, self.total)
        self.plan = None

    def choose_folder(self):
        value = QFileDialog.getExistingDirectory(self, "Album output folder", self.folder.text())
        if value:
            self.folder.setText(value)

    def add_range(self, title=None, start=0, stop=None):
        row = self.table.rowCount()
        self.table.insertRow(row)
        title_item = QTableWidgetItem(title or f"Track {row + 1}")
        self.table.setItem(row, 0, title_item)
        for col, value in ((1, start), (2, self.total if stop is None else stop)):
            field = QDoubleSpinBox()
            field.setRange(0, self.total)
            field.setDecimals(3)
            field.setSingleStep(.1)
            field.setValue(min(self.total, max(0, value)))
            field.setKeyboardTracking(False)
            self.table.setCellWidget(row, col, field)
        self.table.selectRow(row)

    def add_selected(self):
        if len(self.selected) != 1:
            self.note.setText("Select exactly one timeline clip before adding a clip range.")
            return
        clip = self.selected[0]
        self.add_range(Path(clip.get("title") or Path(clip["path"]).stem).stem,
                       clip["start"], clip["start"] + clip["length"] / clip["speed"])

    def move(self, delta):
        row = self.table.currentRow()
        target = row + delta
        if row < 0 or not 0 <= target < self.table.rowCount():
            return
        def data(index):
            return (self.table.item(index, 0).text(),
                    self.table.cellWidget(index, 1).value(),
                    self.table.cellWidget(index, 2).value())
        values = [data(i) for i in range(self.table.rowCount())]
        values[row], values[target] = values[target], values[row]
        self.table.removeRow(0)
        self.table.setRowCount(0)
        for value in values:
            self.add_range(*value)
        self.table.selectRow(target)

    def remove(self):
        if self.table.rowCount() > 1:
            self.table.removeRow(self.table.currentRow())

    def accept_plan(self):
        try:
            if not self.album.text().strip():
                raise ValueError("Enter an album title.")
            if not self.tracks.isChecked() and not self.continuous.isChecked():
                raise ValueError("Choose separate tracks, a continuous master, or both.")
            sections = [{"title": self.table.item(i, 0).text(),
                         "start": self.table.cellWidget(i, 1).value(),
                         "stop": self.table.cellWidget(i, 2).value()}
                        for i in range(self.table.rowCount())]
            sections = validate_sections(sections, self.total)
            folder = Path(self.folder.text()).expanduser()
            if not folder.is_dir():
                raise ValueError("Choose an existing output folder.")
            self.plan = dict(album=self.album.text().strip(), artist=self.artist.text().strip(),
                             folder=str(folder.resolve()), sections=sections,
                             tracks=self.tracks.isChecked(), continuous=self.continuous.isChecked(),
                             format=self.format.currentText(), rate=int(self.rate.currentText()),
                             bitrate=int(self.bitrate.currentText()))
            self.accept()
        except Exception as exc:
            QMessageBox.warning(self, "Album Maker", str(exc))
