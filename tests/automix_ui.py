import copy
import os
import tempfile
from pathlib import Path

profile = tempfile.TemporaryDirectory()
os.environ.update(
    HOME=profile.name, QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy"
)
from fusion import QApplication, QDialogButtonBox, QMessageBox, Qt, QTimer, Studio, app
from PyQt5.QtTest import QTest
from engine import FF, analyze, clip, sp

application = app()
window = Studio()
window.resize(1280, 720)
window.show()
for name, bpm in (("Opening", 120), ("Second", 122)):
    path = Path(profile.name) / (name + ".wav")
    sp.check_call(FF + ["-f", "lavfi", "-i", "sine=440:d=10", str(path)])
    analysis = analyze(path)
    analysis.update(title=name, bpm=bpm, confidence=0.9, key="C", offset=0.12)
    window.media[str(path)] = analysis
    window.d["files"].append(str(path))

window.d["clips"] = [clip(analysis, 3)]
original = copy.deepcopy(window.d["clips"])
window.refresh()
window.lib.selectAll()


def review():
    dialog = application.activeModalWidget()
    if screenshot := os.environ.get("FUSION_AUTOMIX_CAPTURE"):
        dialog.grab().save(screenshot)
    dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Apply).click()


def configure():
    dialog = application.activeModalWidget()
    dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok).click()
    QTimer.singleShot(60, review)


QTimer.singleShot(60, configure)
window.autoMix()
assert window.d["clips"][:1] == original and len(window.d["clips"]) == 3
assert window.d["clips"][1]["start"] == 10
window.back()
assert window.d["clips"] == original
window.back(True)
assert len(window.d["clips"]) == 3
assert window.recovery.exists()

results = []
QMessageBox.information = lambda _w, title, body: results.append(body)
window.mixHealth()
for _ in range(500):
    if not window.busy:
        break
    QTest.qWait(20)
assert results and "LUFS" in results[0] and "dBTP" in results[0]


def copy_tracklist():
    dialog = application.activeModalWidget()
    from PyQt5.QtWidgets import QPushButton

    next(
        b for b in dialog.findChildren(QPushButton) if b.text() == "Copy tracklist"
    ).click()
    dialog.accept()


QTimer.singleShot(60, copy_tracklist)
window.tracklist()
assert (
    "Opening" in QApplication.clipboard().text()
    and "Second" in QApplication.clipboard().text()
)
window.seek(11)
window.play()
for _ in range(75):
    if window.player and window.player.running:
        break
    QTest.qWait(20)
assert window.player and window.player.running
window.edit(lambda: window.d.update(clips=original))
QTest.qWait(800)
assert window.player is None
assert "No audio" not in window.msg.text()
window.dirty = False
window.close()
print("Automix review, append, undo/redo, level scan, and playback drain passed")
