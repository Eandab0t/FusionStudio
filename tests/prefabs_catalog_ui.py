"""Offscreen Prefabs link-out catalog and prefilled provenance workflow."""
import os, tempfile
from unittest.mock import patch

profile = tempfile.TemporaryDirectory()
os.environ.update(HOME=profile.name, XDG_CONFIG_HOME=profile.name,
                  QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")
from PyQt5.QtWidgets import QFileDialog, QMessageBox
from PyQt5.QtCore import QUrl
from PyQt5.QtGui import QDesktopServices
from fusion import Studio, app
from prefabs import Prefabs, SOURCES

application = app()
studio = Studio()
studio.resize(1280, 720)
studio.show()
dialog = Prefabs(studio, lambda label, fn: __import__("fusion").button(label, fn),
                 lambda *widgets: __import__("fusion").row(*widgets))
dialog.show()
application.processEvents()
assert dialog.width() <= 1280 and dialog.height() <= 720
assert dialog.source_picker.count() == len(SOURCES) >= 4
assert all(source["source"].startswith("https://") and source["license"] and source["terms"]
           for source in SOURCES)
ccnc = next(i for i, source in enumerate(SOURCES) if source["license"] == "CC BY-NC 4.0")
dialog.source_picker.setCurrentIndex(ccnc)
application.processEvents()
assert "NON-COMMERCIAL ONLY" in dialog.source_terms.text()

opened = []
with patch.object(QDesktopServices, "openUrl", side_effect=lambda url: opened.append(url.toString()) or True):
    dialog.open_source()
assert SOURCES[ccnc]["source"] in opened

chosen = []
with patch.object(QMessageBox, "warning", return_value=QMessageBox.Ok), \
     patch.object(QFileDialog, "getOpenFileNames", return_value=(("unused.wav",), "")), \
     patch.object(studio, "dialog", side_effect=lambda title, fields: chosen.extend(fields) or list(SOURCES[ccnc]["prefill"])), \
     patch.object(studio, "job"):
    dialog.add(SOURCES[ccnc])
assert [field[1] for field in chosen] == list(SOURCES[ccnc]["prefill"])

normal = next(source for source in SOURCES if source["license"] == "CC0 1.0")
captured = []
with patch.object(QFileDialog, "getOpenFileNames", return_value=(("unused.wav",), "")), \
     patch.object(studio, "dialog", side_effect=lambda title, fields: captured.extend(fields) or list(normal["prefill"])), \
     patch.object(studio, "job"):
    dialog.add(normal)
assert [field[1] for field in captured] == list(normal["prefill"])
dialog.close()
studio.close()
application.processEvents()
print("Prefabs: verified link-out sources, CC BY-NC warning, and provenance prefill passed at 1280x720")
