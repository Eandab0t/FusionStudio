import os
from pathlib import Path
import tempfile

profile = tempfile.TemporaryDirectory()
os.environ.update(
    HOME=profile.name,
    XDG_CONFIG_HOME=profile.name,
    QT_QPA_PLATFORM="offscreen",
    SDL_AUDIODRIVER="dummy",
)
from fusion import (
    QApplication,
    QColor,
    Qt,
    Studio,
    app,
    binding_map,
    project_color,
)
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QToolButton
from engine import FF, analyze, clip, sp

application = app()
window = Studio()
window.show()
window.resize(1280, 720)
window.activateWindow()
QTest.qWait(60)
assert window._manager is None and window.beatPage is None and window.settingsPage is None
for key in ("beatlab", "beatalign", "smartsync", "downloads", "visualizer", "prefabs"):
    assert window.findChild(QToolButton, "nav-" + key).isHidden()
assert window.findChild(QToolButton, "nav-extensions").text() == "Extensions"
window.prefs.setValue("prefabs", True)
assert window.addonEnabled("prefabs")  # Legacy preference is honored.
window.setAddonEnabled("prefabs", False)
assert not window.addonEnabled("prefabs")
window.ecoToggle.click()
assert window.eco and window.timer.interval() == 30
assert window.prefs.value("performanceProfile") == "Battery Saver"
window.ecoToggle.click()
assert not window.eco and window.timer.interval() == 20
assert window.prefs.value("performanceProfile") == "Balanced"
window.settingsHub()
assert window.pages.currentWidget() is window.settingsPage
assert window.settingsPage.tabs.count() == 2
assert window.settingsPage.tabs.tabText(1) == "Performance"
assert window.settingsPage.tabs.currentIndex() == 0 and window._manager is None
assert window.settingsPage.tabs.widget(1).isAncestorOf(window.settingsPage.analysis_cache)
assert not window.settingsPage.tabs.widget(0).isAncestorOf(window.settingsPage.analysis_cache)
window.settingsPage.tabs.setCurrentIndex(1)
assert window.settingsPage.workers.value() == 2 and window._manager is None
window.settingsPage.workers.setValue(3)
assert window.prefs.value("mediaWorkerLimit") == 3 and window._manager is None
window.settingsPage.workers.setValue(2)
window.settingsPage.eco.setChecked(True)
assert window.eco and window.settingsPage.profiles.currentText() == "Battery Saver"
window.settingsPage.eco.setChecked(False)
assert not window.eco
window.showTools()
assert window.manager.addons.windowTitle().endswith("Extensions")
assert window.manager.tabs.tabText(0) == "Download Media"
window.applyPerformance("Battery Saver")
assert window.manager.pool.maxThreadCount() == 1
window.settingsPage.workers.setValue(3)
assert window.manager.pool.maxThreadCount() == 1
window.applyPerformance("Balanced")
assert window.manager.slots.value() == 3 and window.manager.pool.maxThreadCount() == 3
window.settingsPage.workers.setValue(2)
enable = window.manager.addon_checks["beatlab"]
enable.setChecked(True)
window.manager.addons.close()
window.activateWindow()
assert window.addonEnabled("beatlab")
assert window.findChild(QToolButton, "nav-beatlab").isVisible()
window.showBeatLab()
beat = window.beatPage
QTest.qWait(30)
assert window.pages.currentWidget() is window.beatFrame and beat.isVisible()
assert (window.width(), window.height()) == (1280, 720)
beat.table.setCurrentCell(0, 0)
beat.table.setFocus()
hits_before = dict(beat.pattern["hits"])
QTest.keyClick(beat.table, Qt.Key_Return)
assert beat.pattern["hits"] != hits_before
QTest.keyClick(beat.table, Qt.Key_Z, Qt.ControlModifier)
assert beat.pattern["hits"] == hits_before
window.showLibrary()
assert not beat.isVisible() and not beat.sampler.timer.isActive()
assert window.libraryPane.isVisible() and window.editor.isHidden()
window.showBeatLab()
assert window.beatPage is beat
beat.reject()
assert window.beatPage is None and window.editor.isVisible()
enable.setChecked(False)
assert not window.addonEnabled("beatlab")

from ui_settings import read_theme

theme = Path(profile.name) / "theme.json"
asset = Path(profile.name) / "icon.png"
asset.write_bytes((Path(__file__).resolve().parents[1] / "packaging/fusion-studio-32.png").read_bytes())
theme.write_text('{"accent": "#48C3B2", "icon": "icon.png"}')
accent, icon = read_theme(theme)
assert accent == "#48C3B2" and not icon.isNull()
window.settingsPage.change_theme(str(theme))
assert window.prefs.value("themeFile") == str(theme)
window.settingsPage.change_theme("")
theme.write_text('{"accent": "#48C3B2", "icon": "../icon.png"}')
try:
    read_theme(theme)
except ValueError:
    pass
else:
    raise AssertionError("Theme accepted an out-of-directory icon")

try:
    binding_map({"One": "A", "Two": "B"}, {"One": "B"})
except ValueError:
    pass
else:
    raise AssertionError("Accepted duplicate shortcut")
try:
    binding_map({"One": "A"}, {"One": "not a key"})
except ValueError:
    pass
else:
    raise AssertionError("Accepted invalid key")
assert project_color(None, "#48C3B2").name() == "#48c3b2"

window.find.setFocus()
QTest.keyClicks(window.find, "s g")
assert window.find.text() == "s g" and not window.keys["Split at cursor"].isEnabled()
window.find.clear()
window.applyBindings({"Fit timeline": "Ctrl+F"})
import json

window.prefs.setValue("keys", json.dumps(window.bindings))
window.applyLayout("Timeline Focus")
assert window.panel.isHidden() and window.libraryPane.isHidden()
window.applyLayout("Studio")
assert not window.panel.isHidden() and not window.libraryPane.isHidden()
window.applyLayout("Touchscreen")
assert window.tl.h == 140
window.applyLayout("bogus")
assert window.tl.h == 96 and window.prefs.value("layout") == "Studio"

p = Path(profile.name) / "test.wav"
sp.check_call(FF + ["-f", "lavfi", "-i", "sine=440:d=5", str(p)])
m = analyze(p)
wclip = clip(m, 0)
wclip.update(gain_points=[[0, 0], [1, 1]])
window.media[str(p)] = m
window.d.update(files=[str(p)], clips=[wclip])
window.sel = {wclip["id"]}
window.refresh()
window.edit(
    lambda: (
        wclip.update(color="#b54d66"),
        window.d["lanes"][0].update(color="#357676"),
    )
)
assert wclip["color"] == "#b54d66"
window.resetClipColors()
assert "color" not in wclip
window.back()
assert window.one()["color"] == "#b54d66"
window.path = str(Path(profile.name) / "project.fusion")
window.save()
window.applyLayout("Automation")
window.close()

restored = Studio()
restored.show()
assert restored.bindings["Fit timeline"] == "Ctrl+F"
assert restored.libraryPane.isHidden() and restored.tl.h == 140
restored.load(str(Path(profile.name) / "project.fusion"))
for _ in range(100):
    if not restored.busy:
        break
    QTest.qWait(30)
assert restored.d["clips"][0]["color"] == "#b54d66"
assert restored.d["lanes"][0]["color"] == "#357676"
assert restored.d["clips"][0]["gain_points"] == [[0, 0], [1, 1]]
restored.applyLayout("Studio")
restored.sel = {restored.d["clips"][0]["id"]}
restored.refresh()
restored.resize(1280, 720)
QTest.qWait(100)
assert restored.width() == 1280 and restored.height() == 720
from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QComboBox, QPushButton, QTableWidget


def edit_points():
    dialog = application.activeModalWidget()
    dialog.findChild(QComboBox).setCurrentText("Hold")
    dialog.findChild(QTableWidget).item(0, 1).setText("25")
    next(b for b in dialog.findChildren(QPushButton) if b.text() == "Apply").click()


QTimer.singleShot(60, edit_points)
restored.gainPoints()
assert restored.one()["gain_mode"] == "Hold"
assert restored.one()["gain_points"][0][1] == 0.25
if capture := os.environ.get("FUSION_WORKSPACE_CAPTURE"):
    restored.grab().save(capture)
restored.dirty = False
restored.close()
print("Workspace layout, project colors, and shortcut persistence passed")
