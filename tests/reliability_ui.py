import os
import tempfile
from unittest.mock import patch

profile = tempfile.TemporaryDirectory()
os.environ.update(HOME=profile.name, XDG_CONFIG_HOME=profile.name,
                  QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")
from PyQt5.QtWidgets import QMessageBox
from beatlab import BeatLab, new_pattern
from fusion import Studio, app, button, row, spin

application = app()
studio = Studio()
studio.show()
assert abs(studio.snap_time(.63, mode=.25)-.625) < .00001
studio.posn = 1.25
assert studio.snap_time(1.3, mode="playhead") == 1.25
assert studio.snap_time(1.8, mode="playhead") == 1.8
studio.applyPerformance("Battery Saver")
assert studio.manager.slots.value() == 1
studio.applyPerformance("Balanced")
assert studio.manager.slots.value() == 2
studio.applyPerformance("High Quality")
assert studio.timer.interval() == 16
lab = BeatLab(studio, new_pattern(165), button, row, spin)
lab.toggle_hit(0, 0)
lab.jam()
lab.toggle_hit(0, 1)
lab.output("timeline")
assert not studio.d["clips"]
assert len(lab.pattern["hits"]) == 2
with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
    lab.jam()
assert list(lab.pattern["hits"]) == ["0:0"]
assert lab.jam_snapshot is None
assert not studio.d.get("beat_patterns")
lab.done(0)
studio.close()
application.processEvents()
print("Snapping, preview profiles and Beat Lab jam isolation passed")
