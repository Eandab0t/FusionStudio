"""Native settings pages and data-only appearance extensions."""
import json
from pathlib import Path

from PyQt5.QtCore import QSignalBlocker, Qt
from PyQt5.QtGui import QIcon, QImageReader
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QSpinBox, QTabWidget, QWidget,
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


class SettingsPages(QTabWidget):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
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
        self.action(workspace, "Manage layouts…", studio.layoutChooser)
        self.action(workspace, "Edit keyboard shortcuts…", studio.shortcuts)

        performance = self.page("Performance")
        profiles = QComboBox()
        profiles.addItems(["Battery Saver", "Balanced", "High Quality"])
        profiles.setCurrentText(studio.prefs.value("performanceProfile", "Balanced"))
        profiles.currentTextChanged.connect(
            lambda value: self.setting("performanceProfile", value,
                                       lambda: studio.applyPerformance(value)))
        performance.addRow("Preview profile", profiles)
        cache = QSpinBox()
        cache.setRange(0, 32768)
        cache.setSuffix(" MiB")
        cache.setValue(studio.prefs.value("analysisCacheMiB", 2048, type=int))
        cache.editingFinished.connect(lambda: studio.setCacheLimit(cache.value()))
        performance.addRow("Analysis cache", cache)

        extensions = self.page("Extensions")
        self.extension_checks = {}
        for name, (open_view, preference) in studio.ui_extensions.items():
            if preference:
                toggle = QCheckBox(name)
                toggle.setChecked(studio.prefs.value(preference, False, type=bool))
                toggle.toggled.connect(
                    lambda on, key=preference: self.setting(key, on, studio.updateExtensionNavigation)
                )
                self.extension_checks[preference] = toggle
                extensions.addRow(toggle)
            self.action(extensions, f"Open {name}", open_view)
        self.action(extensions, "Manage downloader and stem separator", studio.showTools)

        support = self.page("Support")
        self.action(support, "Open diagnostics", studio.showDiagnostics)
        self.action(support, "Check for updates", lambda: studio.checkUpdate(manual=True))
        self.update_theme_label()

    def refresh_extensions(self):
        for key, toggle in self.extension_checks.items():
            blocker = QSignalBlocker(toggle)
            toggle.setChecked(self.studio.prefs.value(key, False, type=bool))
            del blocker

    def page(self, label):
        panel = QWidget()
        self.addTab(panel, label)
        return QFormLayout(panel)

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
