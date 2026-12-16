import json
import os
import tempfile
import wave
from pathlib import Path
from zipfile import ZipFile

os.environ.update(QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication
from fusion import Studio, app

application = app()
studio = Studio()
studio.show()
studio.showDiagnostics()
dialog = studio.diagnostics_dialog
dialog.notes.setPlainText("private user note, secret=/home/someone")
dialog.start_button.click()
with tempfile.TemporaryDirectory() as tmp:
    source = Path(tmp) / "private-track.wav"
    with wave.open(str(source), "wb") as audio:
        audio.setparams((1, 2, 44100, 0, "NONE", ""))
        audio.writeframes(bytes(44100 * 2 * 8))
    studio.add([str(source)])
    for _ in range(150):
        if not studio.busy:
            break
        QTest.qWait(20)
    assert not studio.busy and studio.d["clips"]
    studio.play()
    for _ in range(20):
        QTest.keyClick(studio.scroll.horizontalScrollBar(), Qt.Key_Right)
        studio.tl.update()
        QTest.qWait(30)
    studio.stop()
    dialog.stop_button.click()
    for _ in range(180):
        if dialog.result:
            break
        QTest.qWait(20)
    assert dialog.result and studio.diagnostic is None
    perf = dialog.result["performance"]
    assert perf["application"]["timeline_paint_ms"]["count"] > 0
    assert perf["application"]["waveform_render_ms"]["count"] > 0
    assert perf["application"]["scroll_input_to_paint_ms"]["count"] > 0
    assert perf["events"]["audio_pumps"] > 0 and perf["events"]["audio_underruns"] >= 0
    from scripts.diagnostics import load_report, write_bundle
    path = Path(tmp) / "report.zip"
    write_bundle(path, dialog.result)
    assert load_report(path) == dialog.result
    with ZipFile(path) as archive:
        assert set(archive.namelist()) == {"system.json", "performance.json", "summary.md", "application.log"}
        output = b"".join(archive.read(name) for name in archive.namelist())
        for secret in (b"private-track.wav", b"/home/someone", b"secret="):
            assert secret not in output
    dialog.copy()
    assert "Fusion Studio performance diagnostics" in QApplication.clipboard().text()
studio.dirty = False
studio.close()
print("Modeless recording during import, playback, scrolling and private bundle export passed")
