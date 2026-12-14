from fusion import *
import statistics

a = app()
w = Studio()
w.resize(1280, 720)
w.show()
m = dict(
    path="/fixture.wav",
    duration=20,
    bpm=120,
    key="C",
    offset=0,
    title="Fixture",
    artist="",
    confidence=0.9,
    peaks=[0.4] * 500,
)
w.media[m["path"]] = m
w.d["files"] = [m["path"]]
w.d["clips"] = [clip(m, i % 2, i * 18) for i in range(200)]
w.tl.zoom = 0.25
w.refresh()
a.processEvents()
samples = []
for i in range(33):
    start = time.perf_counter()
    w.tl.repaint()
    samples.append((time.perf_counter() - start) * 1000)
print(round(statistics.median(samples[3:]), 3))
w.dirty = False
w.close()
