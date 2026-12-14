import os
import tempfile
import time
from pathlib import Path

profile = tempfile.TemporaryDirectory()
os.environ.update(HOME=profile.name, XDG_CONFIG_HOME=profile.name,
                  QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")

from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from beatlab import BeatLab, new_pattern
from fusion import Studio, app, button, row, spin

application = app()
studio = Studio()
studio.resize(1280, 720)
studio.show()
studio.prefs.setValue("beatLab", True)
dialog = BeatLab(studio, new_pattern(120), button, row, spin)
dialog.show()
dialog.activateWindow()
QTest.qWait(50)
dialog.mode.setCurrentIndex(1)
dialog.place_brick(0, 4, "Roll")
assert len(dialog.pattern["hits"]) == 4
dialog.mode.setCurrentIndex(0)
assert len(dialog.pattern["hits"]) == 4
dialog.table.setCurrentCell(0, 0)
dialog.table.setFocus()
QTest.keyClick(dialog.table, Qt.Key_Space)
assert len(dialog.pattern["hits"]) == 5
dialog.restore(dialog.history, dialog.future)
assert len(dialog.pattern["hits"]) == 4
dialog.restore(dialog.future, dialog.history)
assert len(dialog.pattern["hits"]) == 5
dialog.resize(950, 570)
QTest.qWait(120)
assert dialog.minimumSizeHint().width() < 1280
assert dialog.minimumSizeHint().height() < 720
if os.environ.get("FUSION_BEAT_SCREENSHOT"):
    assert dialog.grab().save(os.environ["FUSION_BEAT_SCREENSHOT"])

dialog.repeat.setChecked(True)
dialog.output("preview")
deadline = time.monotonic() + 12
while (studio.busy or dialog.pending) and time.monotonic() < deadline:
    QTest.qWait(20)
assert studio.player and studio.beat_preview.is_file()
QTest.qWait(2600)
assert studio.player and studio.player.repeating
preview_path = studio.beat_preview
studio.stop()
assert not preview_path.exists()

dialog.output("timeline")
deadline = time.monotonic() + 12
while (studio.busy or dialog.pending) and time.monotonic() < deadline:
    QTest.qWait(20)
assert len(studio.d["clips"]) == 1
pattern_id = studio.d["clips"][0]["beat_pattern"]
assert len(studio.d["beat_patterns"][pattern_id]["hits"]) == 5
studio.back()
assert not studio.d["clips"]
studio.back(True)
project = Path(profile.name) / "beat.fusion"
studio.path = str(project)
studio.save()
studio.prefs.setValue("beatLab", False)
studio.load(str(project))
deadline = time.monotonic() + 12
while studio.busy and time.monotonic() < deadline:
    QTest.qWait(20)
assert studio.d["clips"][0]["beat_pattern"] == pattern_id
assert len(studio.d["beat_patterns"][pattern_id]["hits"]) == 5
print("Beat Lab: mode switching, keyboard placement, undo, loop preview, timeline and project persistence passed")
