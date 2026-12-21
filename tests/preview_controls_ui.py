import os
import subprocess as sp
import tempfile
from pathlib import Path
from unittest.mock import patch

home = tempfile.TemporaryDirectory()
os.environ.update(
    HOME=home.name,
    XDG_CONFIG_HOME=home.name,
    QT_QPA_PLATFORM="offscreen",
    SDL_AUDIODRIVER="dummy",
)

from PyQt5.QtCore import QEvent, QPointF, Qt
from PyQt5.QtGui import QMouseEvent
from PyQt5.QtTest import QTest
from fusion import FF, Studio, analyze, app, clip
import transport

application = app()
studio = Studio()
studio.resize(1280, 720)
studio.show()
QTest.qWait(20)
assert studio.previewQuality() == "Balanced"
assert not studio.scrubAudioEnabled()

source = Path(home.name) / "scrub-tone.wav"
sp.check_call(
    FF + ["-f", "lavfi", "-i", "sine=frequency=440:duration=8", str(source)]
)
media = analyze(source)
studio.media[str(source)] = media
studio.d["files"] = [str(source)]
studio.d["clips"] = [clip(media, 0)]
studio.refresh()

# Profile changes provide reasonable starting defaults, while explicit quality
# and scrub preferences survive a restart even when Battery Saver is selected.
studio.applyPerformance("Battery Saver")
assert studio.prefs.value("previewQuality") == "Low"
studio.setPreviewQuality("High")
studio.setScrubAudio(True)
studio.prefs.sync()
studio.close()
application.processEvents()

studio = Studio()
studio.resize(1280, 720)
studio.show()
studio.showStudio()
assert studio.prefs.value("performanceProfile") == "Battery Saver"
assert studio.prefs.value("previewQuality") == "High"
assert studio.scrubAudioEnabled()
studio.media[str(source)] = media
studio.d["files"] = [str(source)]
studio.d["clips"] = [clip(media, 0)]
studio.refresh()
studio.settingsHub()
assert studio.settingsPage.performance["scroll"].horizontalScrollBar().maximum() == 0
studio.showStudio()
QTest.qWait(30)

calls = []
original_graph = transport.graph


def counted_graph(*args, **kwargs):
    calls.append(kwargs.get("preview_quality"))
    return original_graph(*args, **kwargs)


with patch.object(transport, "graph", side_effect=counted_graph):
    start = QPointF(250, 10)
    studio.tl.mousePressEvent(
        QMouseEvent(QEvent.MouseButtonPress, start, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    )
    studio.tl.mouseMoveEvent(
        QMouseEvent(QEvent.MouseMove, QPointF(310, 10), Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
    )
    QTest.qWait(430)
    assert len(calls) == 1, calls
    assert calls[0] == "High"
    # Many pointer events collapse to one pending preview tick, rather than
    # spawning one FFmpeg graph per event.
    for x in range(315, 375, 2):
        studio.tl.mouseMoveEvent(
            QMouseEvent(
                QEvent.MouseMove, QPointF(x, 10), Qt.NoButton,
                Qt.LeftButton, Qt.NoModifier,
            )
        )
    QTest.qWait(80)
    assert len(calls) == 1, calls
    studio.tl.mouseReleaseEvent(
        QMouseEvent(
            QEvent.MouseButtonRelease, QPointF(375, 10), Qt.LeftButton,
            Qt.NoButton, Qt.NoModifier,
        )
    )

assert studio.posn == (375 - 142) / studio.tl.zoom
assert studio.player is None
studio.setScrubAudio(False)
studio.setPreviewQuality("Low")
studio.prefs.sync()
studio.close()
application.processEvents()
print("Performance settings persist at 1280×720; playhead scrub coalesces real audio preview ticks")
