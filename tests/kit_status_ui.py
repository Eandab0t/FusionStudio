"""Beat Lab Amen-kit usability checks: persistent kit/bank/pattern status,
genuine non-silent decode of imported kit samples, the existing "pattern
refers to pads that are not loaded" guard, and the existing audio-output
failure diagnostic.

Uses a synthetic, generated test kit (never the user's private Amen kit,
which must never be committed to this repository or placed in tests).
Audio here is exercised only through SDL's dummy driver offscreen; no real
speaker output is tested by this file.
"""
import os
import tempfile
import time
import wave
from pathlib import Path

profile = tempfile.TemporaryDirectory()
os.environ.update(HOME=profile.name, XDG_CONFIG_HOME=profile.name,
                  QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")

import numpy as np
from PyQt5.QtTest import QTest
from beatlab import BeatLab, RATE, new_pattern
from fusion import Studio, app, button, row, spin
from kitpack import export_kit, import_kit

application = app()
studio = Studio()
studio.show()
dialog = BeatLab(studio, new_pattern(120), button, row, spin)
dialog.resize(1200, 800)
dialog.show()
dialog.activateWindow()
pads = dialog.sampler


def ready():
    until = time.monotonic() + 35
    while (studio.busy or dialog.pending) and time.monotonic() < until:
        QTest.qWait(20)
    assert not studio.busy


# -- Fresh-profile empty state ------------------------------------------------
assert pads.kit_status.text() == (
    "No kit installed. Use Import kit… to load pads, or Assign sample… to build your own."
), pads.kit_status.text()

# -- Build a synthetic, generated test kit (never the user's private kit) ----
samples_dir = Path(profile.name) / "kit_sources"
samples_dir.mkdir()
sample_paths = {}
for name, freq in (("kick", 90), ("snare", 420)):
    t = np.arange(round(RATE * 0.3)) / RATE
    pcm = (np.sin(2 * np.pi * freq * t) * np.exp(-8 * t) * 12000).astype("<i2")
    path = samples_dir / f"authorized-test-{name}.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(pcm.tobytes())
    sample_paths[name] = path

kit_file = Path(profile.name) / "synthetic.fskit"
banks = {"A": {"name": "Synthetic Amen", "pads": {
    "0": {"name": "Kick", "path": str(sample_paths["kick"]), "start": 0.0, "duration": 0.3},
    "1": {"name": "Snare", "path": str(sample_paths["snare"]), "start": 0.0, "duration": 0.3},
}}}
kit_pattern = {"name": "Test break", "slot": "A", "bank": "A", "bpm": 165, "bars": 1,
               "events": [{"pad": 0, "step": 0, "velocity": 1.0, "bank": "A"}]}
export_kit(kit_file, {"name": "Synthetic Amen Kit", "creator": "Test Suite"}, banks, [kit_pattern])
imported = import_kit(kit_file, Path(profile.name) / "kits")
pads.install_kit(imported)
ready()

# -- Persistent kit/bank/pattern status, distinct from the per-pad caption ---
status = pads.kit_status.text()
assert "Synthetic Amen Kit" in status and "Test Suite" in status, status
assert "Bank A" in status, status
assert "Test break" in status, status

# -- Imported samples actually decode to non-silent audio --------------------
pads.prepare()
until = time.monotonic() + 10
while pads.cache_key is None and time.monotonic() < until:
    QTest.qWait(20)
assert abs(pads.pcm[0]).max() > 0, "Kick pad decoded to silence"
assert abs(pads.pcm[1]).max() > 0, "Snare pad decoded to silence"

# -- Existing guard: a kit pattern referencing pads that are not loaded ------
other_pattern = {"name": "Needs bank B", "slot": "B", "bank": "B", "bpm": 120, "bars": 1,
                  "events": [{"pad": 0, "step": 0, "velocity": 1.0, "bank": "B"}]}
pads.kit_patterns.append(other_pattern)
pads.kit_pattern.addItem(other_pattern["name"])
pads.kit_pattern.setCurrentIndex(pads.kit_pattern.count() - 1)
before = list(dialog.pattern["lanes"])
pads.load_kit_pattern()
assert pads.lab.note.text() == "This pattern refers to pads that are not loaded."
assert dialog.pattern["lanes"] == before, "Guarded load must not touch the active pattern"

# -- Existing audio-output failure diagnostic --------------------------------
import transport


class _FailingOutput:
    def __init__(self, *_a, **_k):
        raise RuntimeError("Simulated SDL output failure (no device)")


real_output = transport.Output
transport.Output = _FailingOutput
try:
    pads.sound(0)
    assert "Simulated SDL output failure" in pads.lab.note.text(), pads.lab.note.text()
finally:
    transport.Output = real_output

print("Beat Lab Amen kit usability: empty state, kit status, non-silent decode, "
      "missing-pad guard, and output-failure diagnostic passed "
      "(offscreen/SDL-dummy only; no real speaker output was tested)")
