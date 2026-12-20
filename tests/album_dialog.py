import os, tempfile
os.environ.update(HOME=tempfile.mkdtemp(), QT_QPA_PLATFORM="offscreen")
from PyQt5.QtWidgets import QApplication, QDoubleSpinBox
from album_ui import AlbumMaker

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
print("Album Maker plan and controls passed")
