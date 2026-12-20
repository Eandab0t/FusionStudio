"""Native Qt album export planner for selected arrangement ranges."""
import tempfile
from pathlib import Path
from PyQt5.QtCore import Qt, QRect, QSize, pyqtSignal
from PyQt5.QtGui import QImage, QImageReader, QPainter, QPen, QColor
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
    QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QInputDialog, QAbstractItemView,
    QSplitter,
)
import album_tools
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


class CropLabel(QLabel):
    """Small, dependency-free drag-to-crop preview for cover artwork."""
    def __init__(self, image, parent=None):
        super().__init__(parent)
        self.image = image
        self.rect = QRect()
        self.origin = None
        self.setMinimumSize(360, 300)
        self.setAlignment(Qt.AlignCenter)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.image.isNull():
            return
        painter = QPainter(self)
        target = self.contentsRect()
        scaled = self.image.size().scaled(target.size(), Qt.KeepAspectRatio)
        x = target.x() + (target.width() - scaled.width()) // 2
        y = target.y() + (target.height() - scaled.height()) // 2
        self.image_rect = QRect(x, y, scaled.width(), scaled.height())
        painter.drawImage(self.image_rect, self.image)
        if self.rect.isValid():
            painter.setPen(QPen(Qt.white, 2, Qt.DashLine))
            painter.fillRect(self.rect, Qt.transparent)
            painter.drawRect(self.rect)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.origin = event.pos()
            self.rect = QRect(self.origin, QSize())
            self.update()

    def mouseMoveEvent(self, event):
        if self.origin is not None:
            self.rect = QRect(self.origin, event.pos()).normalized().intersected(self.image_rect)
            self.update()

    def mouseReleaseEvent(self, event):
        if self.origin is not None:
            self.rect = QRect(self.origin, event.pos()).normalized().intersected(self.image_rect)
            self.origin = None
            self.update()

    def cropped(self):
        if not self.rect.isValid() or self.rect.width() < 12 or self.rect.height() < 12:
            return self.image
        sx = self.image.width() / self.image_rect.width()
        sy = self.image.height() / self.image_rect.height()
        source = QRect(round((self.rect.x()-self.image_rect.x())*sx),
                       round((self.rect.y()-self.image_rect.y())*sy),
                       round(self.rect.width()*sx), round(self.rect.height()*sy))
        return self.image.copy(source.intersected(self.image.rect()))


class AlbumTrackTable(QTableWidget):
    filesDropped = pyqtSignal(list)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            self.filesDropped.emit([url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()])
            event.acceptProposedAction()
        else:
            super().dropEvent(event)


class ArtworkCropDialog(QDialog):
    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Crop album artwork")
        self.setMinimumSize(440, 400)
        reader = QImageReader(str(path))
        size = reader.size()
        if size.width() <= 0 or size.height() <= 0 or size.width()*size.height() > 16_000_000:
            raise ValueError("Image dimensions are invalid or exceed the 16-megapixel limit.")
        self.image = reader.read()
        if self.image.isNull():
            raise ValueError("Could not decode this artwork image.")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Drag a rectangle over the cover. Leave it untouched to keep the full image."))
        self.preview = CropLabel(self.image)
        layout.addWidget(self.preview, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class AlbumStudio(QDialog):
    """Album project editor; reuses Album Maker's existing arrangement renderer."""
    COLUMNS = ("#", "Title", "Artist", "Album artist", "Genre", "Year", "Disc", "Duration", "Comment", "File")

    def __init__(self, studio, parent=None):
        super().__init__(parent or studio)
        self.studio = studio
        self.data = album_tools.empty_album()
        self.path = None
        self.setWindowTitle("Fusion Studio • Album Studio")
        self.resize(1080, 690)
        self.setMinimumSize(780, 520)
        outer = QVBoxLayout(self)
        header = QHBoxLayout()
        self.album = QLineEdit(self.data["title"])
        self.artist = QLineEdit()
        self.year = QLineEdit()
        self.year.setMaxLength(4)
        self.genre = QLineEdit()
        self.comment = QLineEdit()
        for label, widget in (("Album", self.album), ("Album artist", self.artist),
                              ("Year", self.year), ("Genre", self.genre), ("Comment", self.comment)):
            box = QVBoxLayout()
            box.addWidget(QLabel(label))
            box.addWidget(widget)
            header.addLayout(box, 1)
        outer.addLayout(header)

        split = QSplitter(Qt.Horizontal)
        art_panel = QWidget()
        art_layout = QVBoxLayout(art_panel)
        art_layout.setContentsMargins(0, 0, 0, 0)
        self.cover = QLabel("No artwork")
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setMinimumSize(170, 170)
        self.cover.setMaximumSize(260, 260)
        self.cover.setStyleSheet("background:#1B1C21;border:1px solid #383A44;color:#9497A6")
        art_layout.addWidget(self.cover, 0, Qt.AlignTop)
        art_buttons = QHBoxLayout()
        for label, fn in (("Choose / crop…", self.choose_cover), ("Remove", self.remove_cover)):
            button = QPushButton(label)
            button.clicked.connect(fn)
            art_buttons.addWidget(button)
        art_layout.addLayout(art_buttons)
        art_layout.addStretch(1)
        split.addWidget(art_panel)

        tracks_panel = QWidget()
        tracks_layout = QVBoxLayout(tracks_panel)
        tracks_layout.setContentsMargins(0, 0, 0, 0)
        controls = QHBoxLayout()
        for label, fn in (("Add audio…", self.add_audio), ("Import project media…", self.import_project),
                          ("Relink selected…", self.relink_selected),
                          ("Remove selected", self.remove_tracks), ("Bulk edit…", self.bulk_edit)):
            button = QPushButton(label)
            button.clicked.connect(fn)
            controls.addWidget(button)
        tracks_layout.addLayout(controls)
        self.table = AlbumTrackTable(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setDragDropMode(QAbstractItemView.InternalMove)
        self.table.setDragEnabled(True)
        self.table.setAcceptDrops(True)
        self.table.setDropIndicatorShown(True)
        self.table.setDefaultDropAction(Qt.MoveAction)
        self.table.filesDropped.connect(self._append_paths)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(9, QHeaderView.Stretch)
        tracks_layout.addWidget(self.table, 1)
        self.status = QLabel("Drop audio files here • Source files remain untouched")
        tracks_layout.addWidget(self.status)
        split.addWidget(tracks_panel)
        split.setStretchFactor(1, 1)
        outer.addWidget(split, 1)

        options = QHBoxLayout()
        self.export_zip = QCheckBox("Also create ZIP")
        self.make_playlist = QCheckBox("M3U8 playlist")
        self.make_playlist.setChecked(True)
        self.make_cue = QCheckBox("CUE sheet")
        self.make_cue.setToolTip("CUE track boundaries are generated from imported track durations.")
        self.make_master = QCheckBox("Continuous master")
        self.master_format = QComboBox()
        self.master_format.addItems(["wav", "flac", "mp3"])
        self.normalize_master = QCheckBox("Loudness normalize master")
        self.normalize_master.setToolTip("FFmpeg loudnorm is applied only to the rendered continuous master.")
        self.crossfade = QDoubleSpinBox()
        self.crossfade.setRange(0, 12)
        self.crossfade.setDecimals(1)
        self.crossfade.setSuffix(" s crossfade")
        self.crossfade.setSingleStep(.1)
        self.format_note = QLabel("Tags: MP3 / FLAC / M4A / Ogg / WAV / AIFF • CUE: WAV / MP3 • source audio stays untouched")
        self.format_note.setWordWrap(True)
        options.addWidget(self.export_zip)
        options.addWidget(self.make_playlist)
        options.addWidget(self.make_cue)
        options.addWidget(self.make_master)
        options.addWidget(self.master_format)
        options.addWidget(self.normalize_master)
        options.addWidget(self.crossfade)
        options.addWidget(self.format_note, 1)
        outer.addLayout(options)

        buttons = QHBoxLayout()
        for label, fn in (("New", self.new_album), ("Open…", self.open_album),
                          ("Save", self.save_album), ("Save As…", self.save_as),
                          ("Create from arrangement…", self.arrangement)):
            button = QPushButton(label)
            button.clicked.connect(fn)
            buttons.addWidget(button)
        self.export_button = QPushButton("Export album…")
        self.export_button.setDefault(True)
        self.export_button.clicked.connect(self.export)
        buttons.addWidget(self.export_button)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        buttons.addWidget(close)
        outer.addLayout(buttons)

    def snapshot(self):
        tracks = []
        for row in range(self.table.rowCount()):
            cells = [self.table.item(row, col) for col in range(self.table.columnCount())]
            path = cells[9].data(Qt.UserRole) if cells[9] else None
            if not path:
                continue
            base = next((t for t in self.data["tracks"] if t["path"] == path), {})
            tracks.append({**base, "path": path,
                           **{key: cells[col].text() if cells[col] else "" for key, col in
                              (("track", 0), ("title", 1), ("artist", 2), ("albumartist", 3),
                               ("genre", 4), ("year", 5), ("disc", 6), ("comment", 8))}})
        return {"version": album_tools.ALBUM_VERSION, "title": self.album.text().strip(),
                "artist": self.artist.text().strip(), "year": self.year.text().strip(),
                "genre": self.genre.text().strip(), "artwork": self.data.get("artwork", ""),
                "comment": self.comment.text().strip(), "tracks": tracks}

    def _fill(self, data):
        self.data = data
        self.album.setText(data.get("title", ""))
        self.artist.setText(data.get("artist", ""))
        self.year.setText(data.get("year", ""))
        self.genre.setText(data.get("genre", ""))
        self.comment.setText(data.get("comment", ""))
        self.table.setRowCount(0)
        for track in data.get("tracks", []):
            self._append_track(track)
        self._show_cover()

    def _append_track(self, track, row=None):
        row = self.table.rowCount() if row is None else row
        self.table.insertRow(row)
        duration = float(track.get("duration") or 0)
        vals = (track.get("track") or str(row + 1), track.get("title", ""),
                track.get("artist", ""), track.get("albumartist", ""), track.get("genre", ""),
                track.get("year", ""), track.get("disc", "1"),
                f"{int(duration // 60)}:{int(duration % 60):02d}" if duration else "—",
                track.get("comment", ""), Path(track["path"]).name)
        for col, value in enumerate(vals):
            item = QTableWidgetItem(str(value))
            if col == 7:
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            if col == 9:
                item.setData(Qt.UserRole, track["path"])
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                item.setToolTip(track["path"])
                if not Path(track["path"]).is_file():
                    item.setForeground(QColor("#E2615F"))
                    item.setToolTip("Missing audio • use Relink selected to choose its new location")
            self.table.setItem(row, col, item)

    def _append_paths(self, paths, title_overrides=None):
        title_overrides = title_overrides or {}
        if not paths:
            return
        self.status.setText(f"Reading metadata for {len(paths)} audio file(s)…")
        self._queue_scan(lambda: album_tools.scan_audio(paths, title_overrides, self.studio.cancel),
                         "album file import")

    def _queue_scan(self, work, label):
        def complete(result):
            tracks, failures = result
            self._append_tracks(tracks)
            self.status.setText(f"Added {len(tracks)} track(s)" +
                                (" • " + "; ".join(failures[:3]) if failures else ""))
        def finished(result):
            if isinstance(result, Exception):
                self.status.setText(f"{label.capitalize()} stopped • {str(result)[:180]}")
        self.studio.job(work, complete, True, finished=finished, label=label)

    def _append_tracks(self, tracks):
        existing = {self.table.item(row, 9).data(Qt.UserRole) for row in range(self.table.rowCount())}
        for track in tracks:
            if track["path"] not in existing:
                self.data["tracks"].append(track)
                self._append_track(track)
                existing.add(track["path"])

    def add_audio(self):
        paths = QFileDialog.getOpenFileNames(self, "Add audio to album", "",
            "Audio (*.mp3 *.wav *.flac *.m4a *.mp4 *.ogg *.opus *.aiff *.aif)")[0]
        if paths:
            self._append_paths(paths)

    def import_project(self):
        path = QFileDialog.getOpenFileName(self, "Import media from Fusion project", "",
                                            "Fusion project (*.fusion)")[0]
        if not path:
            return
        self.status.setText("Reading project media in background…")
        self._queue_scan(lambda: album_tools.scan_project_media(path, self.studio.cancel),
                         "project media import")

    def remove_tracks(self):
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()}, reverse=True)
        for row in rows:
            self.table.removeRow(row)
        keep = {self.table.item(row, 9).data(Qt.UserRole) for row in range(self.table.rowCount())}
        self.data["tracks"] = [t for t in self.data["tracks"] if t["path"] in keep]

    def relink_selected(self):
        rows = [i.row() for i in self.table.selectionModel().selectedRows()]
        if len(rows) != 1:
            QMessageBox.information(self, "Relink audio", "Select exactly one track to relink.")
            return
        row = rows[0]
        path = QFileDialog.getOpenFileName(self, "Relink album audio", "",
            "Audio (*.mp3 *.wav *.flac *.m4a *.mp4 *.ogg *.opus *.aiff *.aif)")[0]
        if not path:
            return
        previous_path = self.table.item(row, 9).data(Qt.UserRole)
        old = next((dict(track) for track in self.data["tracks"] if track["path"] == previous_path), {})
        self.status.setText("Checking replacement audio…")
        def complete(result):
            tracks, failures = result
            if not tracks:
                self.status.setText("Could not relink audio • " + "; ".join(failures[:2]))
                return
            replacement = tracks[0]
            for key in ("title", "artist", "albumartist", "genre", "year", "track", "disc", "comment"):
                replacement[key] = self.table.item(row, ("track", "title", "artist", "albumartist", "genre", "year", "disc").index(key)).text() if key in ("track", "title", "artist", "albumartist", "genre", "year", "disc") else old.get(key, "")
            self.data["tracks"] = [replacement if item["path"] == previous_path else item for item in self.data["tracks"]]
            self.table.removeRow(row)
            self._append_track(replacement, row)
            self.status.setText("Audio relinked")
        def finished(result):
            if isinstance(result, Exception):
                self.status.setText(f"Audio relink stopped • {str(result)[:180]}")
        self.studio.job(lambda: album_tools.scan_audio([path], cancel=self.studio.cancel),
                        complete, True, finished=finished, label="relink album audio")

    def bulk_edit(self):
        rows = [i.row() for i in self.table.selectionModel().selectedRows()]
        if not rows:
            QMessageBox.information(self, "Bulk edit", "Select one or more album tracks first.")
            return
        fields = {"Title": 1, "Artist": 2, "Album artist": 3, "Genre": 4,
                  "Year": 5, "Disc": 6, "Comment": 8}
        field, ok = QInputDialog.getItem(self, "Bulk edit", "Field", list(fields), 0, False)
        if not ok:
            return
        value, ok = QInputDialog.getText(self, "Bulk edit", f"Set {field} for {len(rows)} tracks")
        if ok:
            for row in rows:
                self.table.item(row, fields[field]).setText(value)

    def choose_cover(self):
        path = QFileDialog.getOpenFileName(self, "Choose album artwork", "", "Artwork (*.jpg *.jpeg *.png)")[0]
        if not path:
            return
        try:
            album_tools.validate_artwork(path)
            crop = ArtworkCropDialog(path, self)
            if crop.exec_() != QDialog.Accepted:
                return
            image = crop.preview.cropped().scaled(1400, 1400, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            with tempfile.NamedTemporaryFile(prefix="fusion-cover-", suffix=".jpg", delete=False) as tmp:
                cover = Path(tmp.name)
            if not image.save(str(cover), "JPEG", 92):
                raise ValueError("Could not save cropped cover image.")
            self.data["artwork"] = str(cover)
            self._show_cover()
        except Exception as exc:
            QMessageBox.warning(self, "Album artwork", str(exc))

    def remove_cover(self):
        self.data["artwork"] = ""
        self._show_cover()

    def _show_cover(self):
        path = self.data.get("artwork")
        pixmap = QImageReader(path).read() if path else QImage()
        if not pixmap.isNull():
            from PyQt5.QtGui import QPixmap
            self.cover.setPixmap(QPixmap.fromImage(pixmap).scaled(220, 220, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.cover.setPixmap(__import__("PyQt5.QtGui", fromlist=["QPixmap"]).QPixmap())
            self.cover.setText("No artwork")

    def new_album(self):
        self.path = None
        self._fill(album_tools.empty_album())

    def open_album(self):
        path = QFileDialog.getOpenFileName(self, "Open Album Studio project", "", "Album Studio (*.falbum)")[0]
        if path:
            try:
                self._fill(album_tools.load_album(path))
                self.path = path
                self.status.setText(f"Opened {Path(path).name}")
            except Exception as exc:
                QMessageBox.warning(self, "Open album", str(exc))

    def save_album(self):
        path = self.path
        if not path:
            path = QFileDialog.getSaveFileName(self, "Save Album Studio project", "album.falbum",
                                                "Album Studio (*.falbum)")[0]
        if path:
            try:
                self.path = album_tools.save_album(path, self.snapshot())
                self.status.setText(f"Saved {Path(self.path).name}")
            except Exception as exc:
                QMessageBox.warning(self, "Save album", str(exc))

    def save_as(self):
        old = self.path
        self.path = None
        self.save_album()
        if not self.path:
            self.path = old

    def arrangement(self):
        self.studio.arrangementAlbum()

    def export(self):
        try:
            data = album_tools.validate_album(self.snapshot())
            if not data["tracks"]:
                raise ValueError("Add at least one track to this album.")
            destination = QFileDialog.getExistingDirectory(self, "Choose parent export folder", str(Path.home() / "Music"))
            if not destination:
                return
            self.export_button.setEnabled(False)
            def complete(paths):
                self.export_button.setEnabled(True)
                self.status.setText(f"Export verified • {len(paths)} files created")
                QMessageBox.information(self, "Album export", "Export complete and metadata verified:\n\n" + "\n".join(paths[:8]))
            def finished(_result):
                self.export_button.setEnabled(True)
            self.studio.job(lambda: album_tools.export_album_files(
                data, destination, self.studio.cancel, self.studio.progress.emit,
                self.export_zip.isChecked(), self.make_playlist.isChecked(), self.make_cue.isChecked(),
                self.make_master.isChecked(), self.normalize_master.isChecked(),
                self.crossfade.value(), self.master_format.currentText()),
                complete, True, finished=finished, label="album metadata and export")
            self.status.setText("Album export running in background • source audio is unchanged")
        except Exception as exc:
            self.export_button.setEnabled(True)
            QMessageBox.warning(self, "Album export", str(exc))
