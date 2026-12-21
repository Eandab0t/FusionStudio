import copy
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

# Compose a new beat in A minor, then add a real chopped fixture.
import numpy as np
import wave
from unittest.mock import patch
from beatlab import KIT, NOTES, RATE
from PyQt5.QtWidgets import QFileDialog, QInputDialog, QMessageBox

dialog = BeatLab(studio, new_pattern(174), button, row, spin)
dialog.resize(1120, 640)
dialog.show()
dialog.activateWindow()
dialog.bars.setValue(4)
dialog.key.setCurrentText("A")
dialog.scale.setCurrentText("Natural minor")
dialog.lock_scale.setChecked(True)
for lane, step in [(0, 0), (0, 8), (1, 4), (1, 12), (2, 2), (2, 6), (2, 10), (2, 14)]:
    dialog.toggle_hit(lane, step)

for voice in ("Bass", "Piano"):
    dialog.library.setCurrentRow(list(KIT).index(voice))
    dialog.add_voice()
dialog.mode.setCurrentIndex(2)
dialog.lane_picker.setCurrentIndex(0)
bass = dialog.lane_picker.currentData()
root_row = next(i for i in range(24) if dialog.row_note(i) == 45)
dialog.toggle_hit(root_row, 0)
dialog.toggle_hit(root_row-1, 0)  # A-sharp is outside A minor.
assert dialog.pattern["hits"][f"{bass}:0"]["notes"] == [45]
dialog.lane_picker.setCurrentIndex(1)
piano = dialog.lane_picker.currentData()
dialog.table.setCurrentCell(0, 0)
with patch.object(QInputDialog, "getItem", return_value=("i–VI–III–VII", True)):
    dialog.progression()
assert len(dialog.pattern["hits"][f"{piano}:0"]["notes"]) == 3
third = dialog.pattern["hits"][f"{piano}:0"]["notes"][1]
dialog.octave.setValue(4)
row_number = next(i for i in range(24) if dialog.row_note(i) == third)
dialog.toggle_hit(row_number, 0)
assert len(dialog.pattern["hits"][f"{piano}:0"]["notes"]) == 2

fixture = Path(profile.name) / "original-break.wav"
t = np.arange(RATE * 2) / RATE
with wave.open(str(fixture), "wb") as wav:
    wav.setparams((1, 2, RATE, 0, "NONE", ""))
    wav.writeframes((12000 * np.sin(2*np.pi*200*t) * np.exp(-30*(t % .25))).astype("<i2").tobytes())
dialog.mode.setCurrentIndex(3)
with patch.object(QFileDialog, "getOpenFileName", return_value=(str(fixture), "")):
    dialog.import_audio(4, transient=True)
deadline = time.monotonic() + 12
while (studio.busy or dialog.pending) and time.monotonic() < deadline:
    QTest.qWait(20)
assert len(dialog.pattern["lanes"]) == 9
dialog.toggle_hit(5, 32)
dialog.mode.setCurrentIndex(0)
QTest.qWait(100)
if prefix := os.environ.get("FUSION_COMPOSITION_SCREENSHOT"):
    assert dialog.grab().save(prefix + "-blocks.png")
    dialog.mode.setCurrentIndex(2)
    dialog.lane_picker.setCurrentIndex(1)
    dialog.octave.setValue(4)
    QTest.qWait(100)
    assert dialog.grab().save(prefix + "-piano.png")
    dialog.mode.setCurrentIndex(0)
target = Path(profile.name) / "composition.wav"
with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")):
    dialog.output("export")
deadline = time.monotonic() + 12
while (studio.busy or dialog.pending) and time.monotonic() < deadline:
    QTest.qWait(20)
with wave.open(str(target)) as wav:
    assert wav.getnframes() == round(RATE * 16 * 60 / 174)
dialog.output("timeline")
deadline = time.monotonic() + 12
while (studio.busy or dialog.pending) and time.monotonic() < deadline:
    QTest.qWait(20)
linked = studio.d["clips"][-1]
assert linked["bpm"] == 174
composition = studio.d["beat_patterns"][linked["beat_pattern"]]
assert composition["key"] == NOTES.index("A")
assert composition["lanes"][5]["path"] == str(fixture)
studio.save()
studio.load(str(project))
deadline = time.monotonic() + 12
while studio.busy and time.monotonic() < deadline:
    QTest.qWait(20)
assert studio.d["beat_patterns"][linked["beat_pattern"]] == composition
print("Composition: A minor bass, edited polyphonic chords, sample chopping, export and reopen passed")

# Build, jam-preview, discard, keep and render a 22-bar song from three linked blocks.
from song_arrangement import expand_arrangement
dialog.resize(1280, 720)
QTest.qWait(60)
assert dialog.size().width() == 1280 and dialog.size().height() == 720
assert "Pad 1" in dialog.sampler.pads[0].accessibleName()
assert "KICK" in dialog.sampler.pads[0].text()
assert dialog.sampler.banks.currentText().startswith("A ·")
dialog.mode.setCurrentIndex(4)
assert dialog.arrange_take("A", 0, 0)
dialog.song_bars.setValue(20)
assert dialog.arrange_take("A", 18, 1)
assert dialog.arrange_take("A", 4, 0)
accepted_arrangement = copy.deepcopy(dialog.pattern["song_arrangement"])
assert accepted_arrangement["bars"] == 22
assert len(accepted_arrangement["blocks"]) == 3
assert dialog.table.item(0, 0).text() == "A · Take A"
assert "missing" not in dialog.table.item(0, 0).toolTip().lower()

# A Jam preview uses the pending linked arrangement; discard restores its prior state.
pre_jam_pattern = copy.deepcopy(dialog.pattern)
dialog.jam()
middle = next(b for b in dialog.pattern["song_arrangement"]["blocks"] if b["start_bar"] == 4)
assert dialog.move_song_block(middle["id"], 0, 8)
dialog.remember()
dialog.pattern["hits"]["0:60"] = {"velocity": .35}
dialog.redraw()
assert "0:60" in expand_arrangement(dialog.pattern)["hits"]
dialog.output("preview")
deadline = time.monotonic() + 20
while (studio.busy or dialog.pending) and time.monotonic() < deadline:
    QTest.qWait(20)
assert studio.player and studio.beat_preview.is_file()
dialog.stop_preview()
with patch("beatlab.QMessageBox.question", return_value=QMessageBox.No):
    dialog.jam()
assert dialog.pattern == pre_jam_pattern

# Keep a second Jam edit and send the linked song as one rendered Studio clip.
dialog.jam()
middle = next(b for b in dialog.pattern["song_arrangement"]["blocks"] if b["start_bar"] == 4)
assert dialog.move_song_block(middle["id"], 0, 8)
with patch("beatlab.QMessageBox.question", return_value=QMessageBox.Yes):
    dialog.jam()
assert next(b for b in dialog.pattern["song_arrangement"]["blocks"]
            if b["id"] == middle["id"])["start_bar"] == 8
dialog.store()
arranged_id = dialog.pattern["id"]
studio.save()
studio.load(str(project))
deadline = time.monotonic() + 12
while studio.busy and time.monotonic() < deadline:
    QTest.qWait(20)
restored = studio.d["beat_patterns"][arranged_id]
assert restored["song_arrangement"]["bars"] == 22
assert len(restored["song_arrangement"]["blocks"]) == 3
assert expand_arrangement(restored)["bars"] == 22
dialog.output("timeline")
deadline = time.monotonic() + 20
while (studio.busy or dialog.pending) and time.monotonic() < deadline:
    QTest.qWait(20)
song_clip = studio.d["clips"][-1]
assert song_clip.get("beat_pattern") == arranged_id
assert studio.d["beat_patterns"][arranged_id]["song_arrangement"]["bars"] == 22
assert len(studio.d["beat_patterns"][arranged_id]["song_arrangement"]["blocks"]) == 3
song_media = studio.media[song_clip["path"]]
expected_seconds = 22 * 4 * 60 / 174
assert abs(song_media["duration"] - expected_seconds) < 1 / RATE
print("Beat Lab: 22-bar song saved, reopened and rendered into the Studio timeline")
