from PyQt5.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

import jobs


class _Signals(QObject):
    finished = pyqtSignal(int, object)


class _CacheScan(QRunnable):
    def __init__(self, generation, path, mode):
        super().__init__()
        self.generation = generation
        self.path = path
        self.mode = mode
        self.signals = _Signals()

    def run(self):
        try:
            result = jobs.stem_cache_status(self.path, self.mode)
        except Exception as exc:
            result = exc
        self.signals.finished.emit(self.generation, result)


class StemSeparationDialog(QDialog):
    """Small settings dialog; fingerprint and cache inspection stay off the UI thread."""

    LABELS = {
        "cached": "✓ Cached",
        "partial": "◐ Partially cached",
        "none": "— Not processed",
    }

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.path = path
        self.generation = 0
        self.cache = {}
        self.pending = True
        self.result_settings = None
        self.setWindowTitle("Separate full source · local CPU")
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.output = QComboBox()
        self.output.addItems(jobs.STEM_PICKS)
        self.quality = QComboBox()
        self.quality.addItems(jobs.STEM_QUALITIES)
        self.regenerate = QCheckBox("Regenerate instead of using cache")
        form.addRow("Output", self.output)
        form.addRow("Quality", self.quality)
        form.addRow("", self.regenerate)
        layout.addLayout(form)

        layout.addWidget(QLabel("Available results for this output"))
        grid = QGridLayout()
        grid.addWidget(QLabel("Quality"), 0, 0)
        grid.addWidget(QLabel("Cache status"), 0, 1)
        self.indicators = {}
        for row, name in enumerate(jobs.STEM_QUALITIES, 1):
            grid.addWidget(QLabel(name), row, 0)
            status = QLabel("Checking…")
            status.setObjectName("stemCache" + name)
            status.setAccessibleName(f"{name} stem cache status")
            self.indicators[name] = status
            grid.addWidget(status, row, 1)
        layout.addLayout(grid)
        self.note = QLabel("Checking existing local stems…")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.action = QPushButton("Checking cache…")
        self.action.setDefault(True)
        self.action.setEnabled(False)
        buttons.addButton(self.action, QDialogButtonBox.AcceptRole)
        layout.addWidget(buttons)
        buttons.rejected.connect(self.reject)
        self.action.clicked.connect(self.accept_settings)
        self.output.currentTextChanged.connect(self.refresh_cache)
        self.quality.currentTextChanged.connect(self.update_action)
        self.regenerate.toggled.connect(self.update_action)
        self.refresh_cache()

    def refresh_cache(self):
        self.generation += 1
        generation = self.generation
        self.pending = True
        self.cache = {}
        self.note.setText("Checking existing local stems…")
        self.action.setEnabled(False)
        self.action.setText("Checking cache…")
        for status in self.indicators.values():
            status.setText("Checking…")
        scan = _CacheScan(generation, self.path, self.output.currentText())
        scan.signals.finished.connect(self.cache_ready)
        # Hold the runnable until completion so its queued Qt signal stays alive.
        self._active_scan = scan
        QThreadPool.globalInstance().start(scan)

    def set_source(self, path):
        if self.path != path:
            self.path = path
        self.result_settings = None
        self.refresh_cache()

    def cache_ready(self, generation, result):
        if generation != self.generation:
            return
        self.pending = False
        if isinstance(result, Exception):
            self.note.setText("Could not inspect the stem cache. Separation will still work.")
            self.cache = {}
            for status in self.indicators.values():
                status.setText("Cache unavailable")
        else:
            self.cache = result
            for quality, state in result.items():
                self.indicators[quality].setText(self.LABELS[state])
            if any(state == "partial" for state in result.values()):
                self.note.setText("Valid cached outputs will be reused; missing outputs may need processing.")
            else:
                self.note.setText("Cache entries are checked against this source, model and quality.")
        self.update_action()

    def update_action(self):
        quality = self.quality.currentText()
        state = self.cache.get(quality, "none")
        if self.pending:
            label = "Checking cache…"
            enabled = False
        elif self.regenerate.isChecked():
            label, enabled = "Regenerate stems", True
        elif state == "cached":
            label, enabled = "Reuse cached stems", True
        elif state == "partial":
            label, enabled = "Complete using cached stems", True
        else:
            label, enabled = "Separate stems", True
        self.action.setText(label)
        self.action.setEnabled(enabled)

    def accept_settings(self):
        self.result_settings = (
            self.output.currentText(),
            self.quality.currentText(),
            not self.regenerate.isChecked(),
        )
        self.accept()
