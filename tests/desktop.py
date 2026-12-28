import errno, tempfile, os, time, resource

home = tempfile.TemporaryDirectory()
os.environ.update(HOME=home.name, SDL_AUDIODRIVER="dummy", QT_QPA_PLATFORM="offscreen")
from fusion import *
from PyQt5.QtTest import QTest
from unittest.mock import patch
from pathlib import Path

root = Path(home.name)
errors = []
QMessageBox.warning = lambda w, t, m: errors.append(m)
a = app()
w = Studio()
w.show()
w.ask = lambda s: True


def wait():
    for i in range(500):
        QTest.qWait(20)
        if not w.busy:
            break
    assert not w.busy and not errors, errors


paths = []
for i in range(3):
    p = root / f"input{i}.mp3"
    sp.check_call(
        FF + ["-f", "lavfi", "-i", f"sine=frequency={440+i*70}:duration=3", str(p)]
    )
    paths.append(str(p))
mime = QMimeData()
mime.setUrls([QUrl.fromLocalFile(p) for p in paths])
event = QDropEvent(QPointF(142, 55), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
w.tl.dropEvent(event)
assert event.isAccepted()
wait()
assert len(w.media) == 3


def drag(start, delta):
    QTest.mousePress(w.tl, Qt.LeftButton, pos=start)
    w.tl.mouseMoveEvent(
        QMouseEvent(
            QEvent.MouseMove,
            QPointF(start + delta),
            Qt.NoButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
    )
    QTest.mouseRelease(w.tl, Qt.LeftButton, pos=start + delta)


box = w.tl.rect(w.d["clips"][0])
drag(box.center(), QPoint(48, 96))
assert w.d["clips"][0]["start"] == 1 and w.d["clips"][0]["lane"] == 1
w.back()
drag(QPoint(box.left() + 1, box.center().y()), QPoint(24, 0))
assert w.d["clips"][0]["src"] == 0.5
w.back()
cs = w.d["clips"]
for c in cs:
    c.update(bpm=100, offset=0)
w.sel = {cs[0]["id"]}
w.backing()
w.sel = {cs[1]["id"]}
cs[1]["bpm"] = 120
w.syncSelected()
assert cs[0]["speed"] == 1 and cs[1]["speed"] == 100 / 120
w.seek(1)
w.cut()
w.duplicate()
w.remove()
w.back()
assert len(w.d["clips"]) == 5
w.back(True)
assert len(w.d["clips"]) == 4
w.sel = {w.d["clips"][1]["id"]}
w.refresh()
next(b for b in w.panel.findChildren(QPushButton) if b.text() == "Radio").click()
assert "Radio" in w.one()["fx"]
QTest.qWait(60)
w.grab().scaledToWidth(850, Qt.SmoothTransformation).save(str(root / "window.png"))
assert w.recovery.exists()
w.load(w.recovery)
wait()
assert len(w.d["clips"]) == 4 and w.dirty
w.path = str(root / "check.fusion")
w.save()
w.new()
w.load(str(root / "check.fusion"))
wait()
assert len(w.d["clips"]) == 4
w.play()
for _ in range(100):
    QTest.qWait(50)
    if w.player and w.player.running and w.player.sent > 0:
        break
assert w.player and w.player.running and w.player.sent>0, w.msg.text()
w.seek(0.25)
QTest.qWait(400)
assert w.player, w.msg.text()
w.stop()
export_button = next(
    button for button in w.findChildren(QPushButton) if button.objectName() == "action-export"
)
def open_export(format_name="wav", start=0.125, end_time=2.375, cancel=False):
    dialog_errors = []
    opened = []

    def configure():
        dialog = a.activeModalWidget()
        try:
            assert isinstance(dialog, QDialog)
            assert dialog.windowTitle().startswith("Export audible lanes")
            opened.append(dialog)
            fields = dialog.findChildren(QDoubleSpinBox)
            assert len(fields) == 2 and all(field.decimals() == 3 for field in fields)
            fields[0].setValue(start)
            fields[1].setValue(end_time)
            assert [field.value() for field in fields] == [start, end_time]
            dialog.findChildren(QComboBox)[0].setCurrentText(format_name)
            action = QDialogButtonBox.Cancel if cancel else QDialogButtonBox.Ok
            dialog.findChild(QDialogButtonBox).button(action).click()
        except Exception as exc:
            dialog_errors.append(exc)
            if isinstance(dialog, QDialog):
                dialog.reject()

    QTimer.singleShot(0, configure)
    export_button.click()
    if dialog_errors:
        raise dialog_errors[0]
    assert opened


project = copy.deepcopy(w.d)
saved_project = (root / "check.fusion").read_bytes()
with patch.object(QFileDialog, "getSaveFileName") as save_as:
    open_export(cancel=True)
    save_as.assert_not_called()
    open_export(start=2, end_time=1)
    save_as.assert_not_called()
assert errors.pop() == "Set the end time after the start time."
with patch.object(QFileDialog, "getSaveFileName", return_value=("", "")):
    open_export()
assert not w.busy
for ext in ("wav", "mp3", "flac"):
    with patch.object(
        QFileDialog, "getSaveFileName", return_value=(str(root / "export"), "")
    ), patch.object(jobs.os, "link", side_effect=OSError(errno.EOPNOTSUPP, "No hard links")):
        open_export(ext)
        wait()
    exported = root / f"export.{ext}"
    assert abs(analyze(exported)["duration"] - 2.25) < 0.06
cancelled_export = root / "cancelled.wav"
run_job = jobs.run
with patch.object(
    QFileDialog, "getSaveFileName", return_value=(str(cancelled_export), "")
), patch.object(
    jobs, "run", side_effect=lambda cmd, cancel, report, total: run_job(
        ["sleep", "15"], cancel, report, total
    )
):
    open_export()
    assert w.busy and w.cancelBtn.isVisible()
    w.cancelBtn.click()
    wait()
assert w.msg.text() == "Export cancelled" and not cancelled_export.exists()
assert w.d == project and (root / "check.fusion").read_bytes() == saved_project
Path(paths[0]).unlink()
w.load(str(root / "check.fusion"))
try:
    wait()
except AssertionError:
    assert errors and "input0" in errors[0]
assert paths[0] not in w.media
w.close()
print(
    "Offscreen pass, process peak KiB",
    resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
)
