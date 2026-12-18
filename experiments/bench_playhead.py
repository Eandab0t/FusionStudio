"""Measure visible playhead updates over three matched dummy-audio windows."""
import json
import tempfile
import wave
from pathlib import Path

import numpy as np
from PyQt5.QtTest import QTest

from fusion import Studio, app
from engine import analyze, clip


application = app()
studio = Studio()
updates = 0
update = studio.tl.update


def count_strips(*args):
    global updates
    if len(args) == 4 and args[2] == 7:
        updates += 1
    return update(*args)


studio.tl.update = count_strips
studio.resize(1280, 720)
studio.show()
studio.applyPerformance("Battery Saver")
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "pulse.wav"
    t = np.arange(44100 * 7) / 44100
    signal = .16 * np.sin(440 * 2 * np.pi * t)
    with wave.open(str(path), "wb") as source:
        source.setparams((1, 2, 44100, 0, "NONE", ""))
        source.writeframes((signal * 32767).astype("<i2").tobytes())
    media = analyze(path)
    studio.media[str(path)] = media
    studio.d["files"].append(str(path))
    studio.d["clips"].append(clip(media, 0))
    studio.refresh()
    for _ in range(3):
        studio.play()
        QTest.qWait(350)
        assert studio.player and studio.player.running
        start = updates
        QTest.qWait(2000)
        assert studio.player and studio.player.running
        print(json.dumps(dict(playhead_hz=(updates-start)/4,
                              underruns=studio.player.underruns)))
        studio.stop()
studio.dirty = False
studio.close()
