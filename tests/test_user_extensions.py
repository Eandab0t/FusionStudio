import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtWidgets import QApplication, QDialog, QMenu, QMainWindow
from user_extensions import UserExtensionHost, default_extension_directory


class FakeStudio(QMainWindow):
    def __init__(self):
        super().__init__()
        self.extensionsMenu = QMenu()
        self.ui_extensions = {"builtin": ("Built in", lambda: None, None)}
        self._manager = None


def make_extension(root, folder, ext_id="example-extension", source=None, manifest=None):
    path = root / folder
    path.mkdir(parents=True, exist_ok=True)
    data = manifest or {
        "manifest_version": 1,
        "id": ext_id,
        "name": "Example Extension",
        "version": "1.0.0",
        "api_version": 1,
        "entry_point": "extension.py",
        "description": "Test extension",
    }
    (path / "manifest.json").write_text(json.dumps(data))
    (path / "extension.py").write_text(source or "def register(context):\n    context.add_action('Hello', lambda: None)\n")
    return path


class UserExtensionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "extensions"
        self.root.mkdir()
        self.studio = FakeStudio()
        self.host = UserExtensionHost(self.studio, self.root)

    def tearDown(self):
        for key in tuple(self.host.loaded):
            self.host.disable(key)
        self.temp.cleanup()

    def test_user_data_location_uses_absolute_xdg_only(self):
        self.assertEqual(default_extension_directory({"XDG_DATA_HOME": "/tmp/data"}, "/home/test"),
                         Path("/tmp/data/fusion-studio/extensions"))
        self.assertEqual(default_extension_directory({"XDG_DATA_HOME": "relative"}, "/home/test"),
                         Path("/home/test/.local/share/fusion-studio/extensions"))

    def test_discovery_does_not_execute_code_and_isolates_malformed_manifest(self):
        marker = Path(self.temp.name) / "executed"
        make_extension(self.root, "good", source=f"from pathlib import Path\nPath({str(marker)!r}).touch()\ndef register(context): pass\n")
        (self.root / "broken").mkdir()
        (self.root / "broken" / "manifest.json").write_text("{")
        records = self.host.refresh()
        self.assertIn("example-extension", records)
        self.assertIn("broken", records)
        self.assertTrue(records["broken"].error)
        self.assertFalse(marker.exists())
        self.assertEqual(self.host.loaded, {})

    def test_duplicate_id_and_entrypoint_symlink_are_rejected(self):
        make_extension(self.root, "copy-a", "shared")
        make_extension(self.root, "copy-b", "shared")
        records = self.host.refresh()
        self.assertIn("Duplicate extension ID", records["shared"].error)
        outside = Path(self.temp.name) / "outside.py"
        outside.write_text("def register(context): pass\n")
        folder = self.root / "link-extension"
        folder.mkdir()
        manifest = {"manifest_version": 1, "id": "link-extension", "name": "Link",
                    "version": "1", "api_version": 1, "entry_point": "extension.py"}
        (folder / "manifest.json").write_text(json.dumps(manifest))
        (folder / "extension.py").symlink_to(outside)
        self.assertIn("symlink", self.host.refresh()["link-extension"].error)

    def test_explicit_load_action_close_cleanup_and_reload(self):
        marker = Path(self.temp.name) / "unloaded"
        source = f"""from pathlib import Path
from PyQt5.QtWidgets import QDialog
def cleanup():
    with open({str(marker)!r}, 'a') as stream:
        stream.write('x')
def register(context):
    def open_window():
        return QDialog()
    context.add_action('Open sample', open_window)
    context.on_unload(cleanup)
def unregister(context):
    pass
"""
        make_extension(self.root, "sample", "sample", source)
        self.host.refresh()
        self.assertEqual(self.host.loaded, {})
        self.host.enable("sample")
        action = self.studio.extensionsMenu.actions()[0]
        action.trigger()
        self.app.processEvents()
        info, module, module_name, context = self.host.loaded["sample"]
        window = context.windows[0]
        self.assertTrue(window.isVisible())
        self.host.disable("sample")
        self.app.processEvents()
        self.assertFalse(window.isVisible())
        self.assertEqual(marker.read_text(), "x")
        self.assertEqual(self.studio.extensionsMenu.actions(), [])
        self.assertNotIn(module_name, __import__("sys").modules)
        self.host.refresh()
        self.host.enable("sample")
        self.studio.extensionsMenu.actions()[0].trigger()
        self.app.processEvents()
        self.host.disable("sample")
        self.assertEqual(marker.read_text(), "xx")

    def test_entrypoint_must_be_in_extension_folder(self):
        folder = make_extension(self.root, "escape", "escape")
        (folder / "manifest.json").write_text(json.dumps({
            "manifest_version": 1, "id": "escape", "name": "Escape", "version": "1",
            "api_version": 1, "entry_point": "../outside.py"}))
        self.assertIn("single Python", self.host.refresh()["escape"].error)


if __name__ == "__main__":
    unittest.main()
