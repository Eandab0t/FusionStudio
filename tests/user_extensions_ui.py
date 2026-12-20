"""Offscreen real-window smoke test for user-extension management at 1280x720."""
import json
import os
import sys
import tempfile
from pathlib import Path

profile = tempfile.TemporaryDirectory()
os.environ.update(HOME=profile.name, XDG_CONFIG_HOME=profile.name,
                  QT_QPA_PLATFORM="offscreen", SDL_AUDIODRIVER="dummy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5.QtWidgets import QApplication, QMessageBox, QDialog
from unittest.mock import patch
from fusion import Studio, app

application = app()
window = Studio()
window.resize(1280, 720)
window.show()
application.processEvents()
assert not window.userExtensionHost.loaded
assert all(not window.addonEnabled(key) for key in window.ui_extensions)

root = Path(profile.name) / "extensions"
root.mkdir()
(root / "sample").mkdir()
sample = root / "sample"
manifest = {"manifest_version": 1, "id": "ui-sample", "name": "UI Sample",
            "version": "1.0.0", "api_version": 1, "entry_point": "extension.py"}
(sample / "manifest.json").write_text(json.dumps(manifest))
cleanup = Path(profile.name) / "cleanup.txt"
(sample / "extension.py").write_text(
    "from PyQt5.QtWidgets import QDialog\n"
    "def cleanup():\n"
    f"    with open({str(cleanup)!r}, 'a') as stream: stream.write('x')\n"
    "def register(context):\n"
    "    context.add_action('Open UI Sample', lambda: QDialog())\n"
    "    context.on_unload(cleanup)\n"
)
(root / "broken").mkdir()
(root / "broken" / "manifest.json").write_text("not json")
window.userExtensionHost.directory = root
manager = window.manager
manager.refreshUserExtensions()
manager.addons.show()
application.processEvents()
assert manager.user_extension_rows["ui-sample"][1].isVisible()
assert manager.user_extension_rows["broken"][2].text() == "Error"
manager.addons.adjustSize()
assert manager.addons.width() <= 1280 and manager.addons.height() <= 720

with patch("fusion.QMessageBox.warning", return_value=QMessageBox.Yes):
    manager.user_extension_rows["ui-sample"][1].setChecked(True)
application.processEvents()
assert "ui-sample" in window.userExtensionHost.loaded
window.extensionsMenu.actions()[0].trigger()
application.processEvents()
loaded = window.userExtensionHost.loaded["ui-sample"]
sample_window = loaded[3].windows[0]
assert isinstance(sample_window, QDialog) and sample_window.isVisible()
manager.user_extension_rows["ui-sample"][1].setChecked(False)
application.processEvents()
assert "ui-sample" not in window.userExtensionHost.loaded
assert not sample_window.isVisible()
assert cleanup.read_text() == "x"
assert not window.extensionsMenu.actions()

manager.refreshUserExtensions()
manager.user_extension_rows["ui-sample"][1].setChecked(True)
assert "ui-sample" in window.userExtensionHost.loaded
manager.user_extension_rows["ui-sample"][1].setChecked(False)
assert cleanup.read_text() == "xx"
(sample / "extension.py").write_text((sample / "extension.py").read_text() + "\n# user-reviewed update\n")
window.prefs.setValue("userExtensions/ui-sample/enabled", True)
window.restoreUserExtensions()
assert "ui-sample" not in window.userExtensionHost.loaded
assert not window.prefs.value("userExtensions/ui-sample/enabled", False, type=bool)
assert window.userExtensionHost.discovered["ui-sample"].needs_review
manager.refreshUserExtensions()
assert manager.user_extension_rows["ui-sample"][2].text() == "Review update"

print("user extensions UI: pass (1280x720, explicit enable, error isolation, unload/reload)")
window.close()
profile.cleanup()
