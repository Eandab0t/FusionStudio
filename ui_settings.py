"""Native settings pages and data-only appearance extensions."""
import json
from pathlib import Path

from PyQt5.QtCore import QSignalBlocker, Qt
from PyQt5.QtGui import QIcon, QImageReader
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox, QLabel, QLineEdit,
    QMessageBox, QPushButton, QScrollArea, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)


def read_theme(filename):
    path = Path(filename)
    if not path.is_file():
        raise ValueError("Choose a local JSON theme file.")
    with path.open("rb") as stream:
        content = stream.read(4097)
    if len(content) > 4096:
        raise ValueError("Use a JSON theme up to 4 KiB.")
    data = json.loads(content)
    if not isinstance(data, dict) or data.keys() - {"accent", "icon"}:
        raise ValueError("Use a JSON object with accent and optional icon.")
    accent = data.get("accent")
    if (not isinstance(accent, str) or len(accent) != 7 or accent[0] != "#"
            or any(c not in "0123456789abcdefABCDEF" for c in accent[1:])):
        raise ValueError("Use a #RRGGBB accent color.")
    icon = QIcon()
    if "icon" in data:
        name = data["icon"]
        if not isinstance(name, str) or Path(name).name != name or not name.lower().endswith(".png"):
            raise ValueError("Use a PNG filename beside the theme.")
        asset = path.parent / name
        if asset.is_symlink() or not asset.is_file() or asset.stat().st_size > 1024 * 1024:
            raise ValueError("Use a local PNG up to 1 MiB.")
        reader = QImageReader(str(asset), b"png")
        size = reader.size()
        if not size.isValid() or not 1 <= size.width() <= 512 or not 1 <= size.height() <= 512:
            raise ValueError("Use a PNG up to 512 × 512 pixels.")
        image = reader.read()
        if image.isNull():
            raise ValueError("The theme icon could not be decoded.")
        icon = QIcon(str(asset))
    return accent, icon


class SettingsPages(QWidget):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 6)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs)
        self.general = self._tab("Settings")
        self.performance = self._tab("Performance")
        self.general_groups = []
        self.performance_groups = []
        self.general_columns = self.performance_columns = 0
        display = self.page("Appearance")
        size = QSpinBox()
        size.setRange(8, 14)
        size.setValue(studio.prefs.value("font", 9, type=int))
        size.valueChanged.connect(lambda value: self.setting("font", value, studio.applyAppearance))
        display.addRow("Font size", size)
        contrast = QCheckBox("Increase contrast")
        contrast.setChecked(studio.prefs.value("contrast", False, type=bool))
        contrast.toggled.connect(lambda value: self.setting("contrast", value, studio.applyAppearance))
        display.addRow(contrast)
        accent = QLineEdit(studio.prefs.value("accent", "#3D6BFF"))
        accent.setPlaceholderText("#RRGGBB")
        accent.editingFinished.connect(lambda: self.set_accent(accent))
        display.addRow("Accent", accent)
        self.theme = QLabel()
        self.theme.setWordWrap(True)
        self.theme.setTextFormat(Qt.PlainText)
        display.addRow("Theme", self.theme)
        self.action(display, "Load theme…", self.load_theme)
        self.action(display, "Reset theme", lambda: self.change_theme(""))

        workspace = self.page("Workspace")
        layouts = QComboBox()
        layouts.addItems(studio.layouts())
        layouts.setCurrentText(studio.prefs.value("layout", "Studio"))
        layouts.currentTextChanged.connect(studio.applyLayout)
        workspace.addRow("Layout", layouts)
        self.action(workspace, "Reset UI Layout", studio.resetLayout)
        self.action(workspace, "Manage layouts…", studio.layoutChooser)

        performance = self.page("Performance", performance=True)
        profiles = self.profiles = QComboBox()
        profiles.addItems(["Battery Saver", "Balanced", "High Quality"])
        profiles.setCurrentText(studio.prefs.value("performanceProfile", "Balanced"))
        profiles.currentTextChanged.connect(
            lambda value: self.setting("performanceProfile", value,
                                       lambda: studio.applyPerformance(value)))
        performance.addRow("Preview profile", profiles)
        quality = self.previewQualities = QComboBox()
        quality.addItems(["Low", "Balanced", "High"])
        quality.setCurrentText(studio.previewQuality())
        quality.currentTextChanged.connect(studio.setPreviewQuality)
        performance.addRow("Preview quality", quality)
        qualityNote = self.qualityNote = QLabel(
            "Low uses 22.05 kHz processing for lighter previews. Balanced keeps the "
            "existing preview path; High favors time-stretch quality. Exports are unchanged."
        )
        qualityNote.setWordWrap(True)
        qualityNote.setObjectName("mutedText")
        performance.addRow(qualityNote)
        scrub = QCheckBox("Scrub audio while dragging the playhead")
        scrub.setChecked(studio.prefs.value("scrubAudio", False, type=bool))
        scrub.setToolTip(
            "Off by default. When enabled, plays short preview-position ticks while "
            "dragging; ticks are coalesced to reduce FFmpeg restarts, so this is not "
            "continuous low-latency scrubbing."
        )
        scrub.toggled.connect(studio.setScrubAudio)
        performance.addRow(scrub)
        eco = self.eco = QCheckBox("Eco mode")
        eco.setToolTip("Limit background jobs and timeline refresh for lower-power editing.")
        eco.setChecked(studio.eco)
        eco.toggled.connect(lambda value: studio.applyPerformance(
            "Battery Saver" if value else "Balanced"))
        performance.addRow(eco)
        workers = self.workers = QSpinBox()
        workers.setRange(1, 4)
        workers.setValue(studio.prefs.value("mediaWorkerLimit", 2, type=int))
        workers.valueChanged.connect(studio.setMediaWorkerLimit)
        performance.addRow("Background media workers", workers)
        storage = self.page("Storage and cache")
        cache = QSpinBox()
        cache.setRange(0, 32768)
        cache.setSuffix(" MiB")
        cache.setValue(studio.prefs.value("analysisCacheMiB", 2048, type=int))
        cache.editingFinished.connect(lambda: studio.setCacheLimit(cache.value()))
        storage.addRow("Analysis cache", cache)

        keyboard = self.page("Keyboard")
        self.action(keyboard, "Edit keyboard shortcuts…", studio.shortcuts)
        support = self.page("Diagnostics and updates")
        self.action(support, "Open diagnostics", studio.showDiagnostics)
        self.action(support, "Check for updates", lambda: studio.checkUpdate(manual=True))
        self.reflow()
        self.update_theme_label()

    def _tab(self, name):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        panel = QWidget()
        grid = QGridLayout(panel)
        grid.setContentsMargins(8, 8, 8, 8)
        grid.setSpacing(8)
        scroll.setWidget(panel)
        self.tabs.addTab(scroll, name)
        return {"scroll": scroll, "grid": grid, "panel": panel}

    def page(self, label, performance=False):
        section = QGroupBox(label)
        groups = self.performance_groups if performance else self.general_groups
        groups.append(section)
        return QFormLayout(section)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow()

    def reflow(self):
        for groups, tab, attr in (
            (self.general_groups, self.general, "general_columns"),
            (self.performance_groups, self.performance, "performance_columns"),
        ):
            columns = 2 if tab["scroll"].viewport().width() >= 900 else 1
            if getattr(self, attr) == columns:
                continue
            setattr(self, attr, columns)
            grid = tab["grid"]
            previous_rows = grid.rowCount()
            while grid.count():
                grid.takeAt(0)
            for row in range(max(previous_rows, len(groups) + 1)):
                grid.setRowStretch(row, 0)
            for index, section in enumerate(groups):
                grid.addWidget(section, index // columns, index % columns, Qt.AlignTop)
            grid.setRowStretch((len(groups) + columns - 1) // columns, 1)

    def scrollToTop(self):
        active = self.general if self.tabs.currentIndex() == 0 else self.performance
        active["scroll"].verticalScrollBar().setValue(0)

    def action(self, page, label, callback):
        control = QPushButton(label)
        control.clicked.connect(lambda: callback())
        page.addRow(control)

    def setting(self, key, value, apply=None):
        self.studio.prefs.setValue(key, value)
        if apply:
            apply()

    def set_accent(self, field):
        color = field.text().strip()
        if len(color) == 7 and color.startswith("#") and all(
                c in "0123456789abcdefABCDEF" for c in color[1:]):
            self.setting("accent", color, self.studio.applyAppearance)
        else:
            field.setText(self.studio.prefs.value("accent", "#3D6BFF"))

    def update_theme_label(self):
        name = self.studio.prefs.value("themeFile", "")
        self.theme.setText(Path(name).name if name else "Default")

    def change_theme(self, filename):
        self.setting("themeFile", filename, self.studio.applyAppearance)
        self.update_theme_label()

    def load_theme(self):
        filename = QFileDialog.getOpenFileName(self, "Load appearance theme", "", "JSON (*.json)")[0]
        if filename:
            try:
                read_theme(filename)
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Theme could not be loaded", str(exc))
                return
            self.change_theme(filename)
