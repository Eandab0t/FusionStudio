"""Offscreen regression test for the bundled Studio Mix View extension.

Loads extensions/studio-mix-view/extension.py exactly the way
user_extensions.UserExtensionHost does (importlib, by absolute file path,
register(context) contract), not via a shortcut import, so this catches
anything that would break the real load path too.
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXTENSION = ROOT / "extensions" / "studio-mix-view" / "extension.py"


class _StubContext:
    def __init__(self):
        self.actions = []

    def add_action(self, label, callback):
        assert isinstance(label, str) and label.strip()
        assert callable(callback)
        self.actions.append((label, callback))

    def on_unload(self, callback):
        pass


def _load_extension():
    spec = importlib.util.spec_from_file_location("studio_mix_view_under_test", EXTENSION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    sys.path.insert(0, str(ROOT))
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])

    module = _load_extension()
    context = _StubContext()
    module.register(context)
    assert len(context.actions) == 1, "extension must register exactly one action"
    label, open_window = context.actions[0]
    assert label == "Open Studio Mix View"

    window = open_window()
    assert window.deck_a.name.text() == "No track loaded"
    assert window.deck_b.name.text() == "No track loaded"
    assert "Load both decks" in window.harmony_label.text()

    import engine

    def fake_analyze_a(file, force=False, cancel=None):
        return {"bpm": 128.0, "key": "C", "duration": 183.4}

    def fake_analyze_b(file, force=False, cancel=None):
        return {"bpm": 128.0, "key": "G", "duration": 200.0}

    # Compatible Camelot keys (C major / G major are adjacent on the wheel):
    # drive each deck through the real set_path() path with a controlled
    # analysis result, the same way a real ffprobe-backed analyze() would
    # feed it, without depending on onset/key detection actually succeeding
    # on a synthetic test tone (nothing elsewhere in this suite relies on
    # that either -- test_automix.py sets bpm directly for the same reason).
    engine.analyze = fake_analyze_a
    window.deck_a.set_path("/fake/a.wav")
    engine.analyze = fake_analyze_b
    window.deck_b.set_path("/fake/b.wav")

    assert window.deck_a.bpm_label.text() == "BPM 128.0"
    assert window.deck_a.key_label.text() == "Key 8B"
    assert window.deck_b.key_label.text() == "Key 9B"
    assert window.deck_a.duration_label.text() == "3:03"
    assert "Compatible Camelot keys" in window.harmony_label.text()
    assert "1.00" in window.harmony_label.text()

    # A bad/missing file must surface a status message, not raise or crash
    # the window -- this is the path a real unreadable file takes too.
    def fake_analyze_bad(file, force=False, cancel=None):
        raise ValueError("ffprobe failed")

    engine.analyze = fake_analyze_bad
    window.deck_a.set_path("/does/not/exist.wav")
    assert "Could not analyze" in window.deck_a.status.text()
    # The last-good analysis must still be showing; a failed reload doesn't
    # blank out what was already loaded.
    assert window.deck_a.bpm_label.text() == "BPM 128.0"

    window.close()
    print("Studio Mix View extension: load path, key/tempo readouts, harmony "
          "compatibility, and failed-analysis handling passed")


if __name__ == "__main__":
    main()
