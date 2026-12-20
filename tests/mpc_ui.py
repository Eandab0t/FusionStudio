import os
import tempfile
import time
import wave
from pathlib import Path
from unittest.mock import patch

profile = tempfile.TemporaryDirectory()
os.environ.update(HOME=profile.name, XDG_CONFIG_HOME=profile.name,
                  QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")

import numpy as np
from PyQt5.QtCore import QMimeData, QPointF, Qt
from PyQt5.QtGui import QDropEvent
from PyQt5.QtTest import QTest
from beatlab import BeatLab, RATE, new_pattern
from fusion import Studio, app, button, row, spin
from sampler import KEYS, NAMES, ORDER, PAD_MIME

application = app()
studio = Studio()
studio.show()
dialog = BeatLab(studio, new_pattern(120), button, row, spin)
dialog.resize(1200, 800)
dialog.show()
dialog.activateWindow()
pads = dialog.sampler


def ready():
    until = time.monotonic()+35
    while (studio.busy or dialog.pending) and time.monotonic() < until:
        QTest.qWait(20)
    assert not studio.busy


source = Path(profile.name) / "authorized-test-fixture.wav"
t = np.arange(round(RATE*16*60/140))/RATE
pcm = (np.sin(2*np.pi*210*t)*np.exp(-16*(t % (60/140)))*12000).astype("<i2")
with wave.open(str(source), "wb") as wav:
    wav.setparams((1, 2, RATE, 0, "NONE", ""))
    wav.writeframes(pcm.tobytes())
pads.import_path(str(source), True)
ready()
QTest.qWait(120)
ready()
assert dialog.pattern["bpm"] == 165 and dialog.pattern["bars"] == 4
assert len(pads.pcm) == 16
assert {lane["path"] for lane in dialog.pattern["pad_banks"]["A"].values()} == {str(source)}
for number, name in enumerate(NAMES):
    assert pads.pad(number)["name"] == name
assert [pads.pad_for(key) for key in KEYS] == list(ORDER)

elapsed = []
with patch("subprocess.Popen", side_effect=AssertionError("Warm pad started a process")):
    for number in ORDER:
        start = time.perf_counter()
        pads.trigger(number)
        elapsed.append((time.perf_counter()-start)*1000)
        assert any(voice[0] == number for voice in pads.voices)
assert studio.output.queued() > 0
assert sum(v[3] for v in pads.voices) <= 1
print(f"16 warm pad handlers: median {np.median(elapsed):.2f} ms, max {max(elapsed):.2f} ms (dummy SDL)")

mime = QMimeData()
mime.setData(PAD_MIME, b"8")
position = dialog.table.visualItemRect(dialog.table.item(0, 0)).center()
drop = QDropEvent(QPointF(position), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
dialog.table.dropEvent(drop)
assert drop.isAccepted()
assert dialog.pattern["lanes"][3]["name"] == "BAR 1a"
pads.record.setChecked(True)
ready()
pads.keyboard.setChecked(True)
dialog.search.setFocus()
hits = len(dialog.pattern["hits"])
QTest.keyClick(dialog.search, Qt.Key_C)
assert len(dialog.pattern["hits"]) == hits
dialog.search.clear()
dialog.table.setFocus()
QTest.keyClick(dialog.table, Qt.Key_C)
assert len(dialog.pattern["hits"]) == hits+1
QTest.keyClick(dialog.table, Qt.Key_Escape)
assert not pads.keyboard.isChecked()
dialog.stop_preview()
original = set(dialog.pattern["hits"])
dialog.bpm.setValue(174)
assert set(dialog.pattern["hits"]) == original
pads.slots.setCurrentText("B")
pads.place(1, 4)
pads.slots.setCurrentText("A")
assert set(dialog.pattern["hits"]) == original
assert pads.sequence(dialog.pattern)["bars"] == 8

for index, voice in ((2, "Bass"), (3, "Piano")):
    pads.banks.setCurrentIndex(index)
    ready()
    pads.place(0, 16)
    assert any(lane.get("voice") == voice for lane in dialog.pattern["lanes"])
dialog.mode.setCurrentIndex(2)
dialog.key.setCurrentText("A")
dialog.scale.setCurrentText("Natural minor")
dialog.lock_scale.setChecked(True)
piano = next(i for i, lane in enumerate(dialog.pattern["lanes"]) if lane.get("voice") == "Piano")
dialog.lane_picker.setCurrentIndex(dialog.lane_picker.findData(piano))
with patch("beatlab.QInputDialog.getItem", return_value=("i–VI–III–VII", True)):
    dialog.progression()
assert any(len(hit.get("notes", [])) == 3 for hit in dialog.pattern["hits"].values())
dialog.mode.setCurrentIndex(0)
pads.banks.setCurrentIndex(0)
ready()
dialog.resize(1200, 800)
QTest.qWait(100)
assert dialog.minimumSizeHint().height() < 720
if screenshot := os.environ.get("FUSION_MPC_SCREENSHOT"):
    assert dialog.grab().save(screenshot)
dialog.output("timeline")
ready()
assert studio.d["clips"][-1]["bpm"] == 174
project = Path(profile.name) / "mpc.fusion"
studio.path = str(project)
studio.save()
studio.load(str(project))
ready()
pattern = studio.d["beat_patterns"][studio.d["clips"][-1]["beat_pattern"]]
assert len(pattern["pad_banks"]["A"]) == 16 and pattern["takes"]["B"]["hits"]
from kitpack import export_kit, import_kit
kit_file = Path(profile.name) / "reusable.fskit"
pad_number = min(map(int, pattern["pad_banks"]["A"]))
kit_pattern = {"name": "Starter", "slot": "A", "bank": "A", "bpm": 165, "bars": 1,
               "events": [{"pad": pad_number, "step": 0, "velocity": 1.0, "bank": "A"}]}
kit_song = {"version": 1, "bars": 20, "tracks": ["Main", "Layer"],
            "loop_start": 0, "loop_end": 20,
            "blocks": [{"id": "block-a", "slot": "A", "track": 0,
                        "start_bar": 19, "length_bars": 1}]}
export_kit(kit_file, {"name": "UI round trip", "creator": "Test"},
           {"A": {"name": "Fixture", "pads": pattern["pad_banks"]["A"]}},
           [kit_pattern], kit_song)
pads.install_kit(import_kit(kit_file, Path(profile.name) / "kits"))
assert pads.kit_pattern.isEnabled() and pads.kit_pattern.currentText() == "Starter"
pads.load_kit_pattern()
ready()
assert dialog.pattern["hits"] and dialog.pattern["bpm"] == 165
assert pads.kit_song.isEnabled()
pads.load_kit_song()
assert dialog.pattern["song_arrangement"]["bars"] == 20
from song_arrangement import expand_arrangement
expanded = expand_arrangement(dialog.pattern)
assert expanded["bars"] == 20 and any(key.endswith(":304") for key in expanded["hits"])
print("Portable kit UI: import, bank installation, editable pattern and 20-bar song passed")
print("MPC sampler: imported 16 pads, drag/drop, recording, focus guards, BPM, banks, chords, timeline, and reopen passed")
