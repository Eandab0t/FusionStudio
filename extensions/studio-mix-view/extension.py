"""Studio Mix View -- an optional two-deck console for comparing two tracks'
key and tempo before you commit them to the Timeline.

Self-contained per Fusion Studio's extension rules: it does not touch the
running Studio window or its project state (no "private internals"). It only
imports two of Fusion Studio's own, already-installed modules alongside it --
`engine` (for the same ffprobe-based analyze()/camelot()/harmony() the rest
of the app uses -- no new dependency, no network, no fabricated numbers) and
`ui_design` (for the shipped color/spacing/type tokens, so this reads as part
of Fusion Studio rather than a different app bolted on). Both are already
loaded in the host process by the time any extension runs.

This is a glance/prep tool, not a second mixing engine: it does not play
audio, and there is no crossfader here -- actual mixing stays on the
Timeline, as the single source of truth for playback. An earlier version of
this extension had a crossfader slider that looked interactive but did
nothing when dragged; it has been removed outright rather than kept as a
disabled placeholder, since this console does not mix audio and a
non-functional control -- enabled or not -- is worse than no control.

The extension host (`user_extensions.ExtensionContext`) exposes only menu
actions and unload cleanup to extensions, not the Studio's own background-job
infrastructure, so each Deck runs its own analysis off the GUI thread with a
small QThreadPool worker instead of blocking the UI on `engine.analyze()`.
Each deck tracks a token that increments on every new load; a result is
applied only if its token still matches the deck's current token and the
deck hasn't been closed, so a slow or failed analysis can never overwrite a
newer one, and nothing touches a window the user has already closed.
"""
from pathlib import Path

from PyQt5.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal
from PyQt5.QtWidgets import (
    QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
    QVBoxLayout,
)

import engine
import ui_design

T = ui_design.TOKENS
AUDIO_FILTER = "Audio files (*.wav *.flac *.mp3 *.m4a *.aac *.ogg *.aiff *.aif);;All files (*)"


def _panel_style():
    return (
        f"background:{T['panel']};border:1px solid {T['border']};"
        f"border-radius:{T['radius']}px;"
    )


def _label(text, size=None, color=None, bold=False):
    label = QLabel(text)
    weight = "600" if bold else "400"
    label.setStyleSheet(
        f"color:{color or T['text']};font-family:'{T['font_ui']}';"
        f"font-size:{size or T['size_body']}pt;font-weight:{weight};"
        "background:transparent;border:none;"
    )
    return label


class _AnalyzeSignals(QObject):
    # token, path, then either the analyze() result dict or the raised
    # Exception -- emitted from the worker's background thread, delivered
    # on the GUI thread via Qt's queued connection.
    done = pyqtSignal(int, str, object)


class _AnalyzeWorker(QRunnable):
    def __init__(self, path, token, signals):
        super().__init__()
        self.path = path
        self.token = token
        self.signals = signals

    def run(self):
        try:
            data = engine.analyze(self.path)
        except Exception as exc:  # ffprobe/decoding failures on a bad file
            self.signals.done.emit(self.token, self.path, exc)
        else:
            self.signals.done.emit(self.token, self.path, data)


class Deck(QFrame):
    """One loaded-or-empty track slot: a load button plus its analysis."""

    on_change = None

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.path = None
        self.bpm = None
        self.key = None
        self._token = 0
        self._closed = False
        self._pool = QThreadPool.globalInstance()
        self._signals = _AnalyzeSignals()
        self._signals.done.connect(self._on_analyzed)
        self.setStyleSheet(_panel_style())
        self.setMinimumWidth(260)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(T["space_md"], T["space_md"], T["space_md"], T["space_md"])
        layout.setSpacing(T["space_sm"])
        layout.addWidget(_label(title, size=T["size_h2"], color=T["plum"], bold=True))
        self.name = _label("No track loaded", color=T["text_dim"])
        self.name.setWordWrap(True)
        layout.addWidget(self.name)
        readout = QHBoxLayout()
        self.bpm_label = _label("BPM —", size=T["size_h1"], bold=True)
        self.key_label = _label("Key —", size=T["size_h1"], bold=True)
        readout.addWidget(self.bpm_label)
        readout.addWidget(self.key_label)
        layout.addLayout(readout)
        self.duration_label = _label("", color=T["text_dim"])
        layout.addWidget(self.duration_label)
        self.status = _label("", color=T["amber"])
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        load = QPushButton("Load track…")
        load.clicked.connect(self.load)
        layout.addWidget(load)
        layout.addStretch(1)

    def load(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load track", "", AUDIO_FILTER)
        if path:
            self.set_path(path)

    def set_path(self, path):
        """Kick off analysis of `path` on a background thread (used by the
        file dialog and by tests). Returns immediately -- the deck's
        readouts update once analysis completes, provided this is still
        the most recently requested load and the deck hasn't been closed
        in the meantime; the UI stays responsive the whole time, even
        against a slow or hung analyzer."""
        self._token += 1
        token = self._token
        self.status.setText("Analyzing…")
        worker = _AnalyzeWorker(path, token, self._signals)
        self._pool.start(worker)

    def mark_closed(self):
        """Called when the window is closing: an analysis still in flight
        is left to finish on its own background thread, but its result is
        discarded instead of touching widgets that are going away."""
        self._closed = True

    def _on_analyzed(self, token, path, result):
        if self._closed or token != self._token:
            return  # superseded by a newer load, or the window has closed
        if isinstance(result, Exception):
            self.status.setText(f"Could not analyze this file: {result}")
            return
        self.status.setText("")
        self.path = path
        self.bpm = result.get("bpm")
        self.key = result.get("key")
        self.name.setText(Path(path).name)
        self.bpm_label.setText(f"BPM {self.bpm:.1f}" if self.bpm else "BPM —")
        self.key_label.setText(f"Key {engine.camelot(self.key)}" if self.key else "Key —")
        duration = result.get("duration") or 0
        self.duration_label.setText(f"{int(duration // 60)}:{int(duration % 60):02d}")
        if self.on_change:
            self.on_change()


class StudioMixView(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Studio Mix View")
        self.resize(760, 320)
        self.setStyleSheet(f"background:{T['canvas']};")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(T["space_lg"], T["space_lg"], T["space_lg"], T["space_lg"])
        outer.setSpacing(T["space_md"])
        outer.addWidget(_label(
            "Compare two tracks' key and tempo before you commit a transition.",
            color=T["text_dim"],
        ))

        decks = QHBoxLayout()
        decks.setSpacing(T["space_lg"])
        self.deck_a = Deck("Deck A")
        self.deck_b = Deck("Deck B")
        self.deck_a.on_change = self._update_harmony
        self.deck_b.on_change = self._update_harmony
        decks.addWidget(self.deck_a)
        decks.addWidget(self.deck_b)
        outer.addLayout(decks, 1)

        outer.addWidget(_label(
            "Mixing happens on the Timeline, not here -- this is a comparison view only.",
            size=T["size_small"], color=T["text_disabled"],
        ))

        self.harmony_label = _label("Load both decks to compare key & tempo.", color=T["text_dim"])
        outer.addWidget(self.harmony_label)

    def _update_harmony(self):
        a, b = self.deck_a, self.deck_b
        if not (a.key and b.key and a.bpm and b.bpm):
            return
        score, note = engine.harmony(a.key, b.key)
        color = {0: T["good"], 1: T["amber"], 2: T["danger"]}[score]
        ratio = max(a.bpm, b.bpm) / min(a.bpm, b.bpm)
        self.harmony_label.setText(f"{note} · tempo ratio {ratio:.2f}×")
        self.harmony_label.setStyleSheet(
            f"color:{color};font-family:'{T['font_ui']}';font-size:{T['size_body']}pt;"
            "font-weight:600;background:transparent;border:none;"
        )

    def closeEvent(self, event):
        self.deck_a.mark_closed()
        self.deck_b.mark_closed()
        super().closeEvent(event)


def register(context):
    def open_window():
        return StudioMixView()

    context.add_action("Open Studio Mix View", open_window)


def unregister(context):
    pass
