"""Exercise manager using the real Qt event loop, local synthetic files, and optionally loopback HTTP."""

import os, tempfile, threading, functools, shutil, wave
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

temp = tempfile.TemporaryDirectory()
root = Path(temp.name)
os.environ.update(HOME=temp.name, QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")
from fusion import *
import acquisition as backend
from PyQt5.QtTest import QTest
from unittest.mock import patch

a = app()
w = Studio()
w.show()
w.ask = lambda _: True
w.showMedia()
m = w.manager


def wait(failed=False):
    for _ in range(3000):
        QTest.qWait(15)
        if not m.active():
            break
    assert not m.active()
    errors = [j["it"].text(3) for j in m.jobs.values() if j["it"].text(1) == "Failed"]
    assert bool(errors) == failed, errors


t = np.arange(44100 * 8) / 44100
with wave.open(str(root / "pulse.wav"), "wb") as out:
    out.setparams((1, 2, 44100, 0, "NONE", ""))
    out.writeframes((0.6 * ((t - 0.15) % 0.5 < 0.005) * 32767).astype("<i2").tobytes())
assert m.pool.maxThreadCount() == 2
m.files.addItem(str(root / "pulse.wav"))
m.enqueue(False)
m.enqueue(False)
assert len(m.jobs) == 1
wait()
assert len(w.d["files"]) == 1 and not w.d["clips"]
assert next(iter(w.media.values()))["bpm"] == 120
m.action("Set backing")
wait()
assert len(w.d["clips"]) == 1 and w.d["back"] and w.d["bpm"] == 120
m.clear()
assert not backend.HISTORY.exists()
m.files.clear()
m.files.addItem(str(root / "retry.wav"))
shutil.copy(root / "pulse.wav", root / "retry.wav")
with patch("acquisition.execute", side_effect=OSError("Temporary failure")):
    m.enqueue(False)
    wait(True)
m.auto.setChecked(False)
m.retry()
while m.active():
    QTest.qWait(20)
assert m.selected()["it"].text(1) == "Completed"
m.auto.setChecked(True)
m.clear()
m.files.clear()
m.files.addItem(str(root / "pulse.wav"))
w.play()
m.fmt.setCurrentText("mp3")
m.enqueue(False)
wait()
assert w.player and w.player.running and w.player.sent>0
w.stop()
m.clear()
# Cancel a real analysis after it starts, without relying on decoder timing.
with wave.open(str(root / "cancel.wav"), "wb") as out:
    out.setparams((1, 2, 44100, 0, "NONE", ""))
    out.writeframes(np.zeros(44100 * 7, dtype="<i2").tobytes())
entered, proceed = threading.Event(), threading.Event()
before = list(w.d["files"])

def pause_analysis(*args, **kwargs):
    entered.set()
    if not proceed.wait(5):
        raise TimeoutError("Test did not release the analysis")
    return analyze(*args, **kwargs)

with patch("manager.analyze", side_effect=pause_analysis):
    m.submit("inspect", str(root / "cancel.wav"))
    try:
        for _ in range(200):
            if entered.is_set() and m.selected()["it"].text(1) == "Running":
                break
            QTest.qWait(10)
        assert entered.is_set() and m.selected()["it"].text(1) == "Running"
        m.cancel()
        assert m.selected()["it"].text(1) == "Stopping"
    finally:
        proceed.set()
    for _ in range(200):
        if not m.active():
            break
        QTest.qWait(10)
    assert not m.active()
    job = m.selected()
    assert job["it"].text(1) == "Cancelled", job["it"].text(3)
    assert job["failure"] == ("Cancelled", "Choose Retry to restart the job.")
    assert w.d["files"] == before
m.clear()

if os.environ.get("FUSION_TEST_WHEEL"):
    backend.HOME.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(os.environ["FUSION_TEST_WHEEL"], backend.WHEEL)
    assert backend.installed()
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        functools.partial(SimpleHTTPRequestHandler, directory=str(root)),
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    m.urls.setPlainText(f"http://127.0.0.1:{server.server_port}/pulse.wav")
    m.authorized.setChecked(True)
    m.details()
    wait()
    assert m.stream.count() >= 2
    m.fmt.setCurrentText("flac")
    m.enqueue(True)
    m.enqueue(True)
    assert len(m.jobs) == 2
    wait()
    assert len(w.d["files"]) == 3 and len(w.d["clips"]) == 1
    assert w.media[w.d["files"][-1]]["bpm"] == 120
    assert b"127.0.0.1" not in backend.HISTORY.read_bytes()
    server.shutdown()
    server.server_close()
    m.clear()
    m.enqueue(True)
    m.cancel()
    wait()
    assert m.selected()["it"].text(1) == "Cancelled"
m.close()
w.close()
print("Manager passed")
