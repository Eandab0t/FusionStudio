"""Offscreen check for independent editor jobs and concurrent editing."""
import os, tempfile, threading, time
os.environ.update(HOME=tempfile.mkdtemp(), SDL_AUDIODRIVER="dummy", QT_QPA_PLATFORM="offscreen")
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QProgressBar, QPushButton
from fusion import Studio, app

application = app()
window = Studio()
window.ask = lambda _: True
window.resize(1280, 720)
window.show()
started = [threading.Event(), threading.Event()]
release = threading.Event()
results = []

def worker(index):
    started[index].set()
    window._reportJobProgress("Progress 25%")
    release.wait(3)
    return index

window.job(lambda: worker(0), lambda value: results.append((0, value)), True, label="first")
window.job(lambda: worker(1), lambda value: results.append((1, value)), True, label="second")
deadline = time.monotonic() + 2
while not all(event.is_set() for event in started) and time.monotonic() < deadline:
    QTest.qWait(10)
assert all(event.is_set() for event in started), "two independent jobs did not overlap"
assert window.busy and window.cancelBtn.isVisible()
window.jobsBtn.click()
assert window._job_center.isVisible()
deadline = time.monotonic() + 2
while window._job_center.rows[1]["bar"].value() != 25 and time.monotonic() < deadline:
    QTest.qWait(10)
row = window._job_center.rows[1]
assert row["bar"].value() == 25
assert row["cancel"].isVisible()

# The editor stays usable while processing is active.
window.master.setValue(-6)
assert window.d["master"] == -6

first = next(job for job in window._jobs.values() if job["label"] == "first")
window._job_center.rows[1]["cancel"].click()
assert first["cancel"].is_set()
release.set()
deadline = time.monotonic() + 4
while window.busy and time.monotonic() < deadline:
    QTest.qWait(10)
assert not window.busy
assert results == [(1, 1)], results
assert not window._jobs
window._job_pool.shutdown(wait=True)
window._job_center.close()
window.close()
print("Independent editor tasks and concurrent editing passed")
