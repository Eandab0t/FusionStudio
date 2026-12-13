import os, tempfile, time
from pathlib import Path

home = tempfile.TemporaryDirectory()
os.environ.update(HOME=home.name, QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")
from fusion import *
from PyQt5.QtTest import QTest
from transport import CAPACITY

a = app()
w = Studio()
w.show()
w.ask = lambda s: True
p = Path(home.name) / "signal.wav"
sp.check_call(FF + ["-f", "lavfi", "-i", "sine=440:d=8", str(p)])
m = analyze(p)
m.update(bpm=120, offset=0)
w.media[str(p)] = m
x, y = clip(m, 0), clip(m, 1)
w.d.update(files=[str(p)], clips=[x, y])
w.sel = {x["id"], y["id"]}
w.refresh()
for width, height in [(1280, 720), (1366, 768)]:
    w.resize(width, height)
    QTest.qWait(50)
    assert w.width() == width and w.height() == height
    assert w.clock.isVisible() and w.panel.horizontalScrollBar().maximum() == 0
assert not w.timer.isActive()
w.ecoToggle.click()
assert w.manager.pool.maxThreadCount() == 1
w.ecoToggle.click()
assert w.manager.pool.maxThreadCount() == 2
w.libraryToggle.click()
assert not w.lib.isVisible()
w.libraryToggle.click()


def apply():
    box = a.activeModalWidget()
    box.findChild(QDialogButtonBox).button(QDialogButtonBox.Apply).click()


QTimer.singleShot(50, apply)
w.transitionEditor()
assert y["start"] == 4
w.audition()
QTest.qWait(500)
assert w.player.running
w.stop()
w.back()
assert w.d["clips"][1]["start"] == 0
w.back(True)
assert w.d["clips"][1]["start"] == 4
w.play()
QTest.qWait(600)
player = w.player
before = player.position()
w.edit(lambda: w.d.update(master=-9))
QTest.qWait(750)
assert (
    w.player is player
    and player.master == -9
    and player.position() > before
    and player.underruns == 0
)
for t in (2, 5, 3, 1):
    w.seek(t)
    QTest.qWait(400)
    assert w.player.position() > t and w.output.queued() <= CAPACITY
w.stop()
c = w.d["clips"][0]
c.update(length=0.25, fx=[])
c.pop("mix_out", None)
w.sel = {c["id"]}
w.loop.setChecked(True)
w.play()
loop = w.player
QTest.qWait(1600)
assert (
    loop is w.player
    and loop.repeating
    and loop.sent > 44100 * 4
    and loop.underruns == 0
)
assert len(loop.loop) == 44100 and 0 <= loop.position() < 0.25
w.stop()
assert not w.timer.isActive()
w.loop.setChecked(False)
w.d["clips"] = [clip(m, i % 2, i * 8) for i in range(450)]
w.sel.clear()
w.refresh()
w.path = str(Path(home.name) / "hour.fusion")
w.save()
w.load(w.path)
for _ in range(200):
    if not w.busy:
        break
    QTest.qWait(20)
assert not w.busy and w.total() == 3600
w.seek(3595)
w.play()
QTest.qWait(700)
assert w.player.running and w.player.position() > 3595
w.stop()
tail = sp.check_output(graph(w.audible(), seek=3598, stop=3600) + ["-f", "s16le", "-"])
assert len(tail) == 2 * 44100 * 4 and any(tail)
w.scroll.horizontalScrollBar().setValue(0)
w.scroll.verticalScrollBar().setValue(0)
w.sel = {w.d["clips"][0]["id"]}
w.refresh()
w.sampleMode()
c = w.one()
w.gainPreset(True)
w.gainPreset(False)
assert len(c["gain_points"]) == 3
box = w.tl.rect(c)
point = QPoint(box.right() - 2, box.top() + 26)
assert w.tl.hit(point)[1] == "right"


def drag(point, offset):
    QTest.mousePress(w.tl, Qt.LeftButton, pos=point)
    w.tl.mouseMoveEvent(
        QMouseEvent(
            QEvent.MouseMove,
            QPointF(point + offset),
            Qt.NoButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
    )
    QTest.mouseRelease(w.tl, Qt.LeftButton, pos=point + offset)


drag(point, QPoint(48, 0))
assert c["length"] == 9 and c["sample"] == 8
point = w.tl.keyPos(c, c["gain_points"][1])
assert w.tl.hit(point)[1] == 1
drag(point, QPoint(-8, 14))
assert c["gain_points"][1][1] < 1
w.back()
assert w.one()["gain_points"][1][1] == 1
from unittest.mock import patch

with patch.object(QApplication, "quit"):
    w.restart()
assert w.relaunch[1] == "dirty" and w.recovery.exists()
assert json.loads(w.recovery.read_text())["clips"][0]["sample"] == 8
w.dirty = False
w.close()
print("Transport, transition, loop and small screens passed")
