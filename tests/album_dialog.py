import os, tempfile, threading, subprocess
from pathlib import Path
from unittest.mock import patch
os.environ.update(HOME=tempfile.mkdtemp(), QT_QPA_PLATFORM="offscreen")
from PyQt5.QtWidgets import QApplication, QDoubleSpinBox, QWidget
from album_ui import AlbumMaker, AlbumStudio
from album_tools import album_track

app = QApplication.instance() or QApplication([])
with tempfile.TemporaryDirectory() as folder:
    dialog = AlbumMaker(90, parent=None)
    dialog.folder.setText(folder)
    dialog.album.setText("Test Release")
    dialog.artist.setText("Fusion Studio")
    dialog.table.item(0, 0).setText("Opening")
    dialog.table.cellWidget(0, 1).setValue(0)
    dialog.table.cellWidget(0, 2).setValue(30)
    dialog.add_range("Finale", 30, 90)
    dialog.move(-1)
    assert dialog.table.item(0, 0).text() == "Finale"
    dialog.move(1)
    assert dialog.table.item(0, 0).text() == "Opening"
    dialog.format.setCurrentText("mp3")
    assert dialog.bitrate.isEnabled()
    dialog.format.setCurrentText("flac")
    assert not dialog.bitrate.isEnabled()
    dialog.accept_plan()
    assert dialog.plan["album"] == "Test Release"
    assert [row["title"] for row in dialog.plan["sections"]] == ["Opening", "Finale"]
    assert dialog.plan["continuous"] and dialog.plan["tracks"]
    dialog.close()
    studio_parent = QWidget()
    workspace = AlbumStudio(studio_parent)
    workspace._append_tracks([{
        "path": os.path.join(folder, "placeholder.flac"), "title": "A track",
        "artist": "An artist", "albumartist": "", "genre": "", "year": "",
        "track": "1", "disc": "1", "duration": 63.5,
    }])
    assert workspace.table.rowCount() == 1
    assert workspace.table.item(0, 1).text() == "A track"
    assert workspace.table.item(0, 7).text() == "1:03"
    assert workspace.snapshot()["tracks"][0]["title"] == "A track"
    workspace.close()
    studio_parent.close()

    class Signal:
        def emit(self, *_args):
            pass
    class FakeStudio(QWidget):
        def __init__(self):
            super().__init__()
            self.cancel = threading.Event()
            self.progress = Signal()
        def job(self, fn, callback, cancellable=False, finished=None, label="task"):
            result = fn()
            callback(result)
            if finished:
                finished(result)
        def arrangementAlbum(self):
            pass

    source = Path(folder) / "export-source.wav"
    subprocess.check_call(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                           "sine=frequency=440:duration=0.3", "-y", str(source)])
    fake = FakeStudio()
    workspace = AlbumStudio(fake)
    workspace._append_tracks([album_track(source)])
    with patch("album_ui.QFileDialog.getExistingDirectory", return_value=folder), \
         patch("album_ui.QMessageBox.information"):
        workspace.export()
    assert (Path(folder) / "Untitled Album" / "Album.m3u8").is_file()
    workspace.close()
    fake.close()
print("Album Maker plan and controls passed")
