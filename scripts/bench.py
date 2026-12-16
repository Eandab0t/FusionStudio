"""Run with PYTHONPATH=. /usr/bin/python3 scripts/bench.py output-dir"""

import os, time, sys, tempfile, subprocess, json, statistics, wave
from pathlib import Path

out = Path(sys.argv[1]).resolve()
out.mkdir(exist_ok=True, parents=True)
if len(sys.argv) == 2:
    with tempfile.TemporaryDirectory() as d:
        env = dict(
            os.environ,
            HOME=d,
            XDG_RUNTIME_DIR=d,
            QT_QPA_PLATFORM="offscreen",
            SDL_AUDIODRIVER="dummy",
        )
        t = time.monotonic()
        p = subprocess.Popen([sys.executable, __file__, str(out), "child"], env=env)
        samples = []
        while p.poll() is None:
            total = cpu = 0
            table = {}
            for entry in Path("/proc").glob("[0-9]*/stat"):
                try:
                    fields = entry.read_text().rsplit(")", 1)[1].split()
                    table.setdefault(int(fields[1]), []).append(int(entry.parent.name))
                except (OSError, ValueError, IndexError):
                    pass
            todo = [p.pid]
            count = 0
            while todo:
                pid = todo.pop()
                path = Path("/proc") / str(pid)
                try:
                    stat = (path / "stat").read_text().rsplit(")", 1)[1].split()
                    total += int(stat[21]) * os.sysconf("SC_PAGE_SIZE")
                    cpu += sum(map(int, stat[11:15]))
                    count += 1
                    todo.extend(table.get(pid, []))
                except (OSError, IndexError):
                    pass
            samples.append(
                (time.monotonic(), total / 1e6, cpu / os.sysconf("SC_CLK_TCK"), count)
            )
            time.sleep(0.05)
        assert not p.returncode
        data = json.loads((out / "phases.json").read_text())
        data["startup"] = round(data.pop("shown") - t, 3)
        for k in ("idle", "play"):
            a, b = data.pop(k)
            rows = [r for r in samples if a < r[0] < b]
            data[k] = dict(
                processes=max(r[3] for r in rows),
                peak_MB=round(max(r[1] for r in rows), 1),
                cpu_pct=round(
                    100 * (rows[-1][2] - rows[0][2]) / (rows[-1][0] - rows[0][0]), 2
                ),
            )
        print(json.dumps(data))
        (out / "results.json").write_text(json.dumps(data, indent=2))
    sys.exit()
from fusion import *
from PyQt5.QtTest import QTest

a = app()
w = Studio()
w.resize(1280, 720)
w.show()
a.processEvents()
data = dict(shown=time.monotonic())
project = os.environ.get("FUSION_BENCH_PROJECT")
if project:
    w.load(project)
    while w.busy:
        QTest.qWait(10)
else:
    paths = []
    for i, name in enumerate(["Reference A", "Reference B"]):
        path = Path.home() / (name + ".wav")
        t = np.arange(44100 * 24) / 44100
        pulse = np.exp(-((t - 0.12) % (60 / (120 - i * 20))) * 10)
        y = (
            np.sin(2 * np.pi * (440 + 110 * i) * t)
            * (0.04 + 0.72 * pulse)
            * (0.7 + 0.25 * np.sin(t * 1.73))
        )
        with wave.open(str(path), "wb") as f:
            f.setparams((1, 2, 44100, 0, "NONE", ""))
            f.writeframes((y * 32767).astype("<i2").tobytes())
        paths.append(str(path))
    w.add(paths)
    while w.busy:
        QTest.qWait(10)
    cs = w.d["clips"]
    assert len(cs) == 2
    cs[1]["start"] = 6
    w.sel = {cs[0]["id"]}
    w.backing()
    w.sel = {cs[1]["id"]}
    w.refresh()
if os.environ.get("FUSION_ECO"):
    w.ecoToggle.click()
w.seek(float(os.environ.get("FUSION_BENCH_START", "8")))
QTest.qWait(100)
for width, height in [(1366, 768), (1280, 720)]:
    w.resize(width, height)
    QTest.qWait(100)
    data[str(width)] = [w.width(), w.height()]
    w.grab().save(str(out / f"{width}.png"))
loop = QEventLoop()
QTimer.singleShot(4000, loop.quit)
t = time.monotonic()
loop.exec_()
data["idle"] = [t, time.monotonic()]
w.play()
QTest.qWait(500)
t = time.monotonic()
QTest.qWait(5000)
data["play"] = [t, time.monotonic()]
assert w.player
data["position"] = round(w.posn, 3)
data["starvations"] = getattr(w.player, "underruns", None)
times = []
for offset in (7, 12, 9, 10, 8):
    t = time.monotonic()
    w.seek(offset)
    times.append((time.monotonic() - t) * 1000)
    QTest.qWait(320)
data["seek_handler_ms"] = round(statistics.median(times), 2)
w.stop()
if not project:
    w.d["clips"] = [clip(w.media[paths[i % 2]], i % 2, i * 24) for i in range(150)]
    w.refresh()
    assert w.total() == 3600
    w.seek(3580)
    w.play()
    QTest.qWait(600)
    assert w.player
    w.stop()
w.dirty = False
w.close()
(out / "phases.json").write_text(json.dumps(data))
