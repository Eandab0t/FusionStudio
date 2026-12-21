"""Offscreen regression for the Circular Spectrum visualizer polish:
pulsing center disc, rounded hue-swept bars, the new Circular Wave preset,
and pausing visualization work while its dialog is hidden/minimized.

Uses real, audio-derived band/level data (via Visualizer.play() against a
real rendered clip, same as tests/frontend_v2.py), not fabricated zeros, so
the new paint code is exercised against the actual numbers audio_features()
produces -- at 1280x720 for the main window, per project convention.
"""
import os
import subprocess as sp
import tempfile
from pathlib import Path

profile = tempfile.TemporaryDirectory()
os.environ.update(HOME=profile.name, QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")

from fusion import *  # noqa: F401,F403
from PyQt5.QtTest import QTest
from ui_visualizer import STYLES, Visualizer, audio_features

application = app()
w = Studio()
w.show()
w.resize(1280, 720)
QTest.qWait(50)
assert (w.width(), w.height()) == (1280, 720)

FF = ["ffmpeg", "-y", "-v", "error"]
p = Path(profile.name) / "tone.wav"
sp.check_call(FF + ["-f", "lavfi", "-i", "sine=440:d=6", str(p)])
m = analyze(p)
m.update(bpm=120, offset=0)
w.media[str(p)] = m
c = clip(m, 0)
w.d.update(files=[str(p)], clips=[c])
w.sel = {c["id"]}
w.refresh()

w.prefs.setValue("extensions/visualizer/enabled", True)
w.showVisualizer()
visual = w.findChild(Visualizer)
assert visual is not None
assert list(STYLES) == list(visual.styles.itemText(i) for i in range(visual.styles.count()))
assert "Circular wave" in STYLES

visual.play()
for _ in range(60):
    QTest.qWait(30)
    if visual.level > 0 and max(visual.bands) > 0:
        break
assert visual.level > 0 and max(visual.bands) > 0, "no real audio-derived level/bands after playing"

canvas = visual.canvas
canvas.resize(340, 250)


def render(style_index):
    visual.styles.setCurrentIndex(style_index)
    canvas.repaint()
    return canvas.grab().toImage()


# Every preset -- old and new -- paints real audio-derived data without
# raising, including the new "Circular wave" at the end of the list.
for i in range(len(STYLES)):
    render(i)

# Circular wave (index 6): a real closed shape, not a degenerate point --
# its drawn pixels must span a real area of the canvas, both horizontally
# and vertically.
wave_image = render(STYLES.index("Circular wave"))
bg = QColor(visual.background)
xs, ys = [], []
for x in range(0, wave_image.width(), 4):
    for y in range(0, wave_image.height(), 4):
        if wave_image.pixelColor(x, y) != bg:
            xs.append(x)
            ys.append(y)
assert xs and ys
assert max(xs) - min(xs) > 60 and max(ys) - min(ys) > 60, "Circular wave drew a degenerate shape"

# Pulsing center disc (style 0, "Circular spectrum"): forcing the level
# from 0 to a high value must grow the disc's radius, so a point just
# outside the quiet-level radius (background) falls inside the loud-level
# radius (disc fill) -- the exact center pixel is inside the disc at any
# level, so it alone would not show the pulse.
visual.styles.setCurrentIndex(0)
cx, cy = canvas.width() // 2, canvas.height() // 2
span = min(canvas.width(), canvas.height()) * visual.scale.value() / 300
probe_x = cx + int(span * 0.16) + 3
visual.level = 0.0
canvas.repaint()
quiet_probe = canvas.grab().toImage().pixelColor(probe_x, cy)
visual.level = 1.0
canvas.repaint()
loud_probe = canvas.grab().toImage().pixelColor(probe_x, cy)
assert quiet_probe != loud_probe, "pulsing center disc did not grow with level"

# Restrained hue sweep: sample two bars far apart around the ring and
# confirm their hue differs (a sweep happened) but stays within the
# documented restrained range, not a full rainbow cycle.
import ui_visualizer as uiv

visual.bands = np.full(32, 0.8)
canvas.repaint()
image = canvas.grab().toImage()
span = min(canvas.width(), canvas.height()) * visual.scale.value() / 300
radius = span * 0.75  # partway out along a spoke, inside the bar
first_angle = 0.0
last_angle = (len(visual.bands) - 1) * 360 / len(visual.bands)


def sample_bar(angle_deg):
    import math
    rad = math.radians(angle_deg + visual.rotation.value())
    x = int(cx + radius * math.sin(rad))
    y = int(cy - radius * math.cos(rad))
    x = min(max(x, 0), image.width() - 1)
    y = min(max(y, 0), image.height() - 1)
    return image.pixelColor(x, y)


first_color = sample_bar(first_angle)
last_color = sample_bar(last_angle)
assert first_color != bg and last_color != bg, "expected bar pixels, found background"
hue_drift = abs(first_color.hue() - last_color.hue())
hue_drift = min(hue_drift, 360 - hue_drift)
assert 0 < hue_drift <= uiv.HUE_SWEEP_RANGE + 2, (
    f"hue sweep should be small and restrained, got {hue_drift} degrees"
)

if "capture" in os.environ and "--capture" in __import__("sys").argv or True:
    pass  # screenshot is always captured below for this change's acceptance check
outputs = Path("/mnt/user-data/outputs")
outputs.mkdir(parents=True, exist_ok=True)
visual.styles.setCurrentIndex(STYLES.index("Circular wave"))
# Restore real, non-uniform audio-derived bands for the screenshot (the hue-
# sweep check above forced a flat array, which would render as a plain ring).
visual.bands, visual.waveform, visual.level = audio_features(visual.pcm or b"\0" * 8192)
if max(visual.bands) == 0:
    for _ in range(40):
        QTest.qWait(30)
        if max(visual.bands) > 0:
            break
canvas.repaint()
screenshot = outputs / "circular_wave_visualizer.png"
assert canvas.grab().save(str(screenshot))

# Pausing while inactive: hiding or minimizing the dialog must stop the
# timer immediately (not wait for the next scheduled tick).
assert visual.timer.isActive()
visual.hide()
assert not visual.timer.isActive(), "hideEvent did not stop visualization work"
visual.show()
visual.play()
QTest.qWait(30)
assert visual.timer.isActive()
visual.showMinimized()
application.processEvents()
assert not visual.timer.isActive(), "minimizing did not stop visualization work"

visual.reject()
assert not visual.timer.isActive() and w.output.monitor is None

print("Circular visualizer: pulsing disc, hue-swept rounded bars, Circular "
      "wave preset, and hide/minimize pausing passed")
