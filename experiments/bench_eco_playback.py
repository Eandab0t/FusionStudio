"""Short, reproducible Eco playback workload for the baseline and candidate."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import wave

import numpy as np
from PyQt5.QtTest import QTest

from engine import clip
from fusion import Studio, app
from scripts.diagnostics import Recorder

count = int(sys.argv[1])
assert count in (2, 8)
if len(sys.argv) == 4:
    import transport
    transport.CAPACITY = transport.BPS * int(sys.argv[2]) // 1000
RATE = 44100
application = app()
window = Studio()
window.resize(1280, 720)
window.show()
window.applyPerformance("Battery Saver")
if len(sys.argv) == 4:
    window.timer.setInterval(int(sys.argv[3]))
application.processEvents()
with tempfile.TemporaryDirectory() as folder:
    t = np.arange(18 * RATE) / RATE
    for index in range(count):
        file = Path(folder) / f"fixture-{index}.wav"
        signal = (.13 * np.sin(2 * np.pi * (220 + index*37) * t)
                  * (.35 + .65*np.exp(-10*(t % .5))))
        with wave.open(str(file), "wb") as source:
            source.setparams((1, 2, RATE, 0, "NONE", ""))
            source.writeframes((signal*32767).astype("<i2").tobytes())
        media = dict(path=str(file), duration=18, bpm=120, offset=0, key="Am",
                     title="Fixture", artist="", confidence=.99, peaks=[.13]*450)
        window.media[str(file)] = media
        window.d["files"].append(str(file))
        item = clip(media, index % 4)
        item.update(gain=-8, speed=1 if index % 2 else 1.04,
                    fx=["High pass", "Clarity"])
        window.d["clips"].append(item)
    window.refresh()
    window.play()
    deadline = time.monotonic()+4
    while not window.player.running and time.monotonic() < deadline:
        QTest.qWait(10)
    assert window.player.running
    recorder = Recorder(7, "Custom test", os.getpid())
    recorder.thread.start()
    window.diagnostic = recorder
    QTest.qWait(6100)
    window.diagnostic = None
    assert window.player and window.player.underruns == 0
    recorder.stop.set()
    recorder.thread.join()
    result = recorder.report()["performance"]
    rows = result["samples"]
    totals = [
        sum(x["cpu_pct"] or 0 for x in row["processes"].values())
        for row in rows[1:] if any(x["cpu_pct"] is not None for x in row["processes"].values())
    ]
    print(json.dumps(dict(tracks=count, underruns=0, cpu_pct=round(float(np.mean(totals)), 2) if totals else None,
                          peak_rss_mib=round(max(sum(x["rss_mib"] or 0 for x in row["processes"].values())
                                               for row in rows),2),
                          pump=result["application"]["audio_pump_ms"],
                          paint=result["application"].get("timeline_paint_ms"))))
    window.stop()
window.dirty = False
window.close()
