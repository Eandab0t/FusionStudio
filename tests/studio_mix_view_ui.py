"""Offscreen regression test for the bundled Studio Mix View extension.

Loads extensions/studio-mix-view/extension.py exactly the way
user_extensions.UserExtensionHost does (importlib, by absolute file path,
register(context) contract), not via a shortcut import, so this catches
anything that would break the real load path too.
"""
import os

# Must be set before any PyQt5 import, matching the convention used by every
# other Qt-touching test in this repo (e.g. tests/test_smart_sync_ui.py) --
# scripts/check.sh does not set these globally, only HOME/XDG_RUNTIME_DIR.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import importlib.util
import sys
import threading
import time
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


def _wait_until(predicate, timeout_s=5, step_ms=20):
    """Pump the Qt event loop (so queued cross-thread signals get
    delivered) until predicate() is true or timeout_s elapses. Bounded --
    never spins forever even if a result never arrives."""
    from PyQt5.QtTest import QTest

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(step_ms)
    return predicate()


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
    assert not hasattr(window, "crossfader"), (
        "the inert crossfader must be removed, not merely hidden/disabled"
    )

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
    # set_path() now dispatches analysis to a background thread, so each
    # assertion below waits (boundedly) for the async result to land.
    engine.analyze = fake_analyze_a
    window.deck_a.set_path("/fake/a.wav")
    assert _wait_until(lambda: window.deck_a.bpm_label.text() != "BPM —"), (
        "deck A analysis never completed"
    )
    engine.analyze = fake_analyze_b
    window.deck_b.set_path("/fake/b.wav")
    assert _wait_until(lambda: window.deck_b.bpm_label.text() != "BPM —"), (
        "deck B analysis never completed"
    )

    assert window.deck_a.bpm_label.text() == "BPM 128.0"
    assert window.deck_a.key_label.text() == "Key 8B"
    assert window.deck_b.key_label.text() == "Key 9B"
    assert window.deck_a.duration_label.text() == "3:03"
    assert _wait_until(lambda: "Compatible Camelot keys" in window.harmony_label.text())
    assert "1.00" in window.harmony_label.text()

    # A bad/missing file must surface a status message, not raise or crash
    # the window -- this is the path a real unreadable file takes too.
    def fake_analyze_bad(file, force=False, cancel=None):
        raise ValueError("ffprobe failed")

    engine.analyze = fake_analyze_bad
    window.deck_a.set_path("/does/not/exist.wav")
    assert _wait_until(lambda: "Could not analyze" in window.deck_a.status.text())
    # The last-good analysis must still be showing; a failed reload doesn't
    # blank out what was already loaded.
    assert window.deck_a.bpm_label.text() == "BPM 128.0"

    window.close()

    # --- Responsiveness + stale-result regression (the async rewrite) ---
    # A deliberately blocked fake analyzer must not freeze the GUI thread,
    # and if a second, faster load supersedes it, the blocked analyzer's
    # late result must never overwrite the newer one once it does return.
    window2 = open_window()
    release_first = threading.Event()
    first_call_started = threading.Event()

    def slow_analyze(file, force=False, cancel=None):
        first_call_started.set()
        # Block the *worker* thread only; the GUI thread/event loop must
        # stay responsive the whole time this is blocked.
        release_first.wait(timeout=10)
        return {"bpm": 90.0, "key": "A", "duration": 60.0}

    def fast_analyze(file, force=False, cancel=None):
        return {"bpm": 174.0, "key": "F", "duration": 30.0}

    engine.analyze = slow_analyze
    window2.deck_a.set_path("/slow/first.wav")
    assert first_call_started.wait(timeout=5), "slow analyzer never started"

    # Prove the GUI thread is not blocked: the event loop still turns over
    # promptly while the worker thread sits inside release_first.wait()
    # above. A frozen GUI thread would make this qWait itself take far
    # longer than its nominal 50ms.
    from PyQt5.QtTest import QTest
    responsive_start = time.monotonic()
    QTest.qWait(50)
    assert time.monotonic() - responsive_start < 2, "GUI thread appears blocked"

    # Supersede the slow load with a second, faster one before the first
    # has had a chance to resolve.
    engine.analyze = fast_analyze
    window2.deck_a.set_path("/fast/second.wav")
    assert _wait_until(lambda: window2.deck_a.bpm_label.text() == "BPM 174.0"), (
        "the newer (faster) load never completed"
    )

    # Now let the stale, slow analysis finish and confirm its late result
    # is discarded rather than overwriting the newer one.
    release_first.set()
    QTest.qWait(300)  # give the stale result a real chance to (wrongly) land
    assert window2.deck_a.bpm_label.text() == "BPM 174.0", (
        "a stale, late-arriving analysis overwrote a newer result"
    )
    assert window2.deck_a.key_label.text() == "Key 7B"
    assert window2.deck_a.path == "/fast/second.wav"

    # Closing the window must also suppress any still-in-flight result --
    # mark_closed() must make _on_analyzed() a no-op rather than touching
    # a dialog that is going away.
    release_hidden = threading.Event()

    def hangs_until_released(file, force=False, cancel=None):
        release_hidden.wait(timeout=10)
        return {"bpm": 60.0, "key": "C", "duration": 10.0}

    engine.analyze = hangs_until_released
    window2.deck_b.set_path("/will/close/before/done.wav")
    window2.close()
    release_hidden.set()
    QTest.qWait(300)  # the late result must be swallowed without raising

    print("Studio Mix View extension: load path, key/tempo readouts, harmony "
          "compatibility, failed-analysis handling, removed crossfader, and "
          "async analysis responsiveness/stale-result handling passed")


if __name__ == "__main__":
    main()
