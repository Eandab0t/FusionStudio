"""Focused GUI regression checks for the independent alpha review changes."""
import os
import tempfile

profile = tempfile.TemporaryDirectory()
os.environ.update(HOME=profile.name, XDG_CONFIG_HOME=profile.name,
                  QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import QPushButton
from beatlab import BeatLab, new_pattern
from diagnostics_ui import Diagnostics
from fusion import Studio, app, button, row, spin
from scripts.diagnostics import VERSION
from ui_design import icon

application = app()
small = icon("play", "#3D6BFF", 24)
large = icon("play", "#9A6DB0", 40)
assert small.actualSize(QSize(48, 48)) == QSize(24, 24)
assert large.actualSize(QSize(48, 48)) == QSize(40, 40)
assert small.cacheKey() != large.cacheKey()
pixel = small.pixmap(QSize(24, 24)).toImage().pixelColor(12, 12)
assert pixel == QColor("#3D6BFF"), pixel.name()

readout = spin(30, 300, 120)
assert readout.objectName() == "numericReadout"
assert "mono" in readout.font().family().lower()
assert readout.alignment() & Qt.AlignRight

studio = Studio()
studio.resize(1280, 720)
dialog = BeatLab(studio, new_pattern(120), button, row, spin)
primary = next(control for control in dialog.findChildren(QPushButton)
               if control.text() == "Send to timeline")
assert primary.objectName() == "hot"
assert "QPushButton#hot" in application.styleSheet()
transport_play = studio.findChild(QPushButton, "transport-play")
assert transport_play and transport_play.objectName() != "hot"
assert "QSpinBox#numericReadout" in application.styleSheet()
assert dialog.table.item(0, 0).background().color().name() == "#3c3c57"
assert dialog.table.item(0, 4).background().color().name() == "#30313b"
assert dialog.table.item(0, 1).background().color().name() == "#1d2027"

diagnostics = Diagnostics(studio)
assert diagnostics.timer.interval() == 100
assert diagnostics.timer.isSingleShot() is False
assert VERSION == "0.1.0~alpha12"

dialog.close()
diagnostics.close()
studio.close()
application.processEvents()
print("Reviewer polish: icon sizing/tints, Beat Lab cues and diagnostics interval passed")
# All assertions above already passed. Debian 13's libqt5svg5 (added so the
# icon-sizing assertions above can run at all -- see the earlier commit)
# segfaults during normal Python/Qt interpreter teardown here: freeing the
# QIcon/QPixmap objects icon()'s lru_cache holds, built from that SVG
# plugin, crashes CI deterministically right after this script's own
# success message prints (confirmed by three isolated reruns, all crashing
# at this exact point; never reproduced on a non-Debian-13 host). Exiting
# immediately skips that teardown path instead of working around it.
os._exit(0)
