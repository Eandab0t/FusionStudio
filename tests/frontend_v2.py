"""Exercise V2 controls with Qt and generated audio, with optional captures."""
import json
import os
import tempfile
import threading
from pathlib import Path

import numpy as np

profile = tempfile.TemporaryDirectory()
os.environ.update(HOME=profile.name, XDG_CONFIG_HOME=profile.name,
                  QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QToolButton
from engine import FF, analyze, anchor, clip, sp
from fusion import Studio, app
import jobs
from ui_alignment import Alignment
from ui_visualizer import Visualizer, audio_features, video_graph

application = app()
window = Studio()
window.resize(1280, 720)
window.show()
QTest.qWait(60)
assert (window.width(), window.height()) == (1280, 720)
assert window.scroll.width() > window.lib.width() + window.panel.width()
capture = os.environ.get("FUSION_V2_CAPTURES")
if capture:
    Path(capture).mkdir(parents=True, exist_ok=True)
    assert window.grab().save(str(Path(capture) / "FusionStudio-Empty-1280x720.png"))

for i, name in enumerate(("Backing loop", "Lead phrase")):
    path = Path(profile.name) / f"{name}.wav"
    signal = f"aevalsrc=0.15*sin(2*PI*{220+110*i}*t)*exp(-7*mod(t+0.4\\,0.5)):d=9"
    sp.check_call(FF + ["-f", "lavfi", "-i", signal, str(path)])
    info = analyze(path)
    window.media[str(path)] = info
    window.d["files"].append(str(path))
    item = clip(info, i, start=i*.23)
    item.update(bpm=120+i*6, offset=.1)
    window.d["clips"].append(item)
window.sel = {item["id"]}
window.refresh()
assert window.panel.horizontalScrollBar().maximum() == 0
window.fitTimeline()
QTest.qWait(60)
if capture:
    for width, height in ((1280, 720), (1366, 768)):
        window.resize(width, height)
        QTest.qWait(80)
        assert (window.width(), window.height()) == (width, height)
        suffix = "" if window.devicePixelRatioF() == 1 else "-scaled"
        assert window.grab().save(str(Path(capture) / f"FusionStudio-V2-{width}x{height}{suffix}.png"))
window.sel = {item["id"] for item in window.d["clips"]}
window.setAddonEnabled("beatalign", True)
window.findChild(QToolButton, "nav-beatalign").click()
dialog = window.findChild(Alignment)
assert dialog and dialog.waveform.isVisible()
if capture and window.devicePixelRatioF() == 1:
    assert dialog.grab().save(str(Path(capture) / "FusionStudio-V2-Alignment.png"))
reference, original = window.pair()
old = original["start"]
dialog.match()
assert dialog.draft["lock"] and dialog.draft["speed"] == 120/126
assert abs((anchor(dialog.draft) - anchor(reference)) % .5) < .0001
dialog.nudge.setValue(15)
dialog.shift()
dialog.commit()
assert original["start"] != old
window.back()
assert window.pair()[1]["start"] == old

# Drag takes into the real integer-step arrangement, then undo.
window.prefs.setValue("beatLab", True)
window.showBeatLab()
lab = window.beatPage
lab.toggle_hit(0, 0)
lab.mode.setCurrentIndex(4)
assert lab.arrangement_bar(17) == 17
assert lab.arrange_take("A", 0, 0)
lab.song_bars.setValue(20)
assert lab.arrange_take("A", 18, 1)
from song_arrangement import expand_arrangement
song = expand_arrangement(lab.pattern)
assert song["bars"] == 20 and "3:288" in song["hits"]
if capture and window.devicePixelRatioF() == 1:
    QTest.qWait(30)
    assert window.grab().save(str(Path(capture) / "FusionStudio-V2-BeatLab.png"))
lab.restore(lab.history, lab.future)
assert len(lab.pattern["song_arrangement"]["blocks"]) == 1
window.showStudio()
assert not lab.sampler.timer.isActive()

# Optional visualizer reads queued PCM and exports a real synchronized video.
window.showVisualizer()
assert not window.findChild(Visualizer)
window.prefs.setValue("extensions/visualizer/enabled", True)
window.showVisualizer()
visual = window.findChild(Visualizer)
visual.play()
for _ in range(50):
    QTest.qWait(30)
    if visual.level > 0:
        break
assert visual.level > 0 and max(visual.bands) > 0
if capture and window.devicePixelRatioF() == 1:
    assert visual.grab().save(str(Path(capture) / "FusionStudio-V2-Visualizer.png"))
visual.reject()
assert not visual.timer.isActive() and window.output.monitor is None

t = np.arange(1024) / 44100
tone = (np.sin(2*np.pi*440*t) * 20000).astype("<i2")
assert audio_features(np.repeat(tone, 2).tobytes())[2] > .4
for waveform in (False, True):
    file = Path(profile.name) / f"visual-{waveform}.mp4"
    args = video_graph(window.audible(), 0, 1, waveform, "#3D6BFF")
    jobs.export(file, args, ["-c:v", "libx264", "-threads:v", "2", "-c:a", "aac", "-shortest"],
                1, threading.Event(), lambda _: None)
    result = json.loads(sp.check_output(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(file)]))
    assert {stream["codec_type"] for stream in result["streams"]} == {"audio", "video"}
    assert all(abs(float(s["duration"])-1) < .12 for s in result["streams"]), [(s["codec_type"], s["duration"], s["start_time"]) for s in result["streams"]]
window.dirty = False
window.close()
application.processEvents()
print("V2 workspaces, alignment, Beat Lab arrangement and real visualizer passed")
