"""Small, opt-in loader for locally installed Python UI extensions.

Extensions execute with Fusion Studio's normal user permissions. This module
validates their metadata and lifecycle, but it is not a security sandbox.
"""
import hashlib
import importlib.util
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

API_VERSION = 1
MAX_MANIFEST_BYTES = 16 * 1024
EXTENSION_ID = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
MANIFEST_KEYS = {"manifest_version", "id", "name", "version", "api_version", "entry_point", "description"}


def default_extension_directory(environ=None, home=None):
    """Return the XDG data location without adding a platformdirs dependency."""
    import os

    environ = os.environ if environ is None else environ
    home = Path.home() if home is None else Path(home)
    base = environ.get("XDG_DATA_HOME")
    if not base or not Path(base).is_absolute():
        base = home / ".local" / "share"
    return Path(base) / "fusion-studio" / "extensions"


@dataclass
class ExtensionInfo:
    id: str
    name: str
    version: str = ""
    description: str = ""
    directory: Path = Path(".")
    entry_point: Path = Path(".")
    error: str = ""
    loaded: bool = False
    needs_review: bool = False


@dataclass
class ExtensionContext:
    """Only exposes menu actions and host-managed cleanup to extensions."""
    _host: object
    info: ExtensionInfo
    actions: list = field(default_factory=list)
    windows: list = field(default_factory=list)
    cleanups: list = field(default_factory=list)

    def add_action(self, label, callback):
        if not isinstance(label, str) or not label.strip() or len(label) > 80:
            raise ValueError("Extension action labels must be 1–80 characters.")
        if not callable(callback):
            raise TypeError("Extension action callback must be callable.")
        from PyQt5.QtWidgets import QAction, QWidget

        action = QAction(label.strip(), self._host.studio)

        def invoke():
            try:
                result = callback()
                if result is not None:
                    if not isinstance(result, QWidget):
                        raise TypeError("An extension action must return a QWidget or None.")
                    self.windows.append(result)
                    result.show()
            except Exception as exc:
                self._host.set_runtime_error(self.info, exc)

        action.triggered.connect(invoke)
        self._host.studio.extensionsMenu.addAction(action)
        self.actions.append(action)
        return action

    def on_unload(self, callback):
        if not callable(callback):
            raise TypeError("Extension cleanup must be callable.")
        self.cleanups.append(callback)


class UserExtensionHost:
    """Discover extensions without executing them, then load only on opt-in."""

    def __init__(self, studio, directory=None):
        self.studio = studio
        self.directory = Path(directory or default_extension_directory())
        self.discovered = {}
        self.loaded = {}
        self.refresh()

    def refresh(self):
        previous = self.discovered
        records = {}
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            children = sorted(self.directory.iterdir(), key=lambda p: p.name.casefold())
        except OSError as exc:
            self.discovered = {"extensions-folder": ExtensionInfo(
                "extensions-folder", "Extensions folder", error=f"Cannot read folder: {exc}")}
            return self.discovered

        for folder in children:
            if folder.name.startswith("."):
                continue
            if folder.is_symlink() or not folder.is_dir():
                continue
            try:
                info = self._read(folder)
            except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
                info = ExtensionInfo(folder.name, folder.name, directory=folder,
                                     error=str(exc)[:240])
            old = previous.get(info.id)
            if old and old.error.startswith(("Runtime error:", "Could not load:")) and not info.error:
                info.error = old.error
            if old and old.needs_review:
                info.needs_review = True
            if info.id in records:
                records[info.id].error = "Duplicate extension ID; all copies are disabled."
                info.error = "Duplicate extension ID; all copies are disabled."
            records[info.id] = info

        for key, record in self.loaded.items():
            if key in records:
                records[key].loaded = True
                records[key].error = record[0].error
        self.discovered = records
        return records

    def _read(self, folder):
        manifest = folder / "manifest.json"
        if manifest.is_symlink() or not manifest.is_file():
            raise ValueError("Missing regular manifest.json file.")
        with manifest.open("rb") as stream:
            raw = stream.read(MAX_MANIFEST_BYTES + 1)
        if len(raw) > MAX_MANIFEST_BYTES:
            raise ValueError("manifest.json exceeds 16 KiB.")
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict) or data.keys() - MANIFEST_KEYS:
            raise ValueError("Manifest has unknown fields or is not an object.")
        required = {"manifest_version", "id", "name", "version", "api_version", "entry_point"}
        if required - data.keys():
            raise ValueError("Manifest is missing required fields.")
        ext_id = data["id"]
        if not isinstance(ext_id, str) or not EXTENSION_ID.fullmatch(ext_id):
            raise ValueError("Extension ID must use lowercase letters, digits, _ or -.")
        if ext_id in getattr(self.studio, "ui_extensions", {}):
            raise ValueError("Extension ID conflicts with a built-in extension.")
        if data["manifest_version"] != 1 or data["api_version"] != API_VERSION:
            raise ValueError("Unsupported manifest or extension API version.")
        for field_name, limit in (("name", 80), ("version", 40), ("entry_point", 100), ("description", 240)):
            value = data.get(field_name, "")
            if not isinstance(value, str) or len(value) > limit:
                raise ValueError(f"Invalid {field_name} field.")
        if not data["name"].strip() or not re.fullmatch(r"[A-Za-z0-9_.-]+\.py", data["entry_point"]):
            raise ValueError("Use a non-empty name and a single Python entry-point filename.")
        root = folder.resolve(strict=True)
        entry = folder / data["entry_point"]
        if entry.is_symlink():
            raise ValueError("Entry point may not be a symlink.")
        if not entry.is_file():
            raise ValueError("Entry point must be a regular file in the extension folder.")
        resolved = entry.resolve(strict=True)
        if resolved.parent != root:
            raise ValueError("Entry point resolves outside the extension folder.")
        return ExtensionInfo(ext_id, data["name"].strip(), data["version"],
                             data.get("description", ""), root, resolved)

    def enable(self, ext_id):
        info = self.discovered.get(ext_id)
        if not info or (info.error and not info.error.startswith(("Runtime error:", "Could not load:"))):
            raise ValueError("Select a valid discovered extension.")
        if ext_id in self.loaded:
            return self.loaded[ext_id]
        # Revalidate at load time to close the discovery/enable TOCTOU window.
        info = self._read(info.directory)
        if info.id != ext_id:
            raise ValueError("Extension identity changed after discovery.")
        info.error = ""
        module_name = "_fusion_user_ext_" + hashlib.sha256(
            (ext_id + str(info.entry_point)).encode("utf-8")).hexdigest()[:20]
        spec = importlib.util.spec_from_file_location(module_name, info.entry_point)
        if spec is None or spec.loader is None:
            raise ValueError("Could not load the extension entry point.")
        module = importlib.util.module_from_spec(spec)
        context = ExtensionContext(self, info)
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
            register = getattr(module, "register", None)
            if not callable(register):
                raise ValueError("Extension must define register(context).")
            register(context)
        except Exception:
            self._cleanup(context, module, module_name)
            raise
        info.loaded = True
        self.loaded[ext_id] = (info, module, module_name, context)
        self.discovered[ext_id] = info
        return self.loaded[ext_id]

    @staticmethod
    def fingerprint(info):
        digest = hashlib.sha256()
        for path in (info.directory / "manifest.json", info.entry_point):
            digest.update(path.read_bytes())
            digest.update(b"\0")
        return digest.hexdigest()

    def disable(self, ext_id):
        record = self.loaded.pop(ext_id, None)
        if not record:
            return
        info, module, module_name, context = record
        info.loaded = False
        self._cleanup(context, module, module_name)
        self.discovered[ext_id] = info

    def _cleanup(self, context, module, module_name):
        # Only resources registered through this API can be guaranteed cleanup.
        for window in reversed(context.windows):
            try:
                window.close()
            except RuntimeError:
                pass
        context.windows.clear()
        for callback in reversed(context.cleanups):
            try:
                callback()
            except Exception as exc:
                self.set_runtime_error(context.info, exc)
        context.cleanups.clear()
        unregister = getattr(module, "unregister", None)
        if callable(unregister):
            try:
                unregister(context)
            except Exception as exc:
                self.set_runtime_error(context.info, exc)
        for action in context.actions:
            self.studio.extensionsMenu.removeAction(action)
            action.deleteLater()
        context.actions.clear()
        sys.modules.pop(module_name, None)

    def set_runtime_error(self, info, exc):
        info.error = f"Runtime error: {type(exc).__name__}: {exc}"[:240]
        if self.studio._manager is not None:
            self.studio._manager.updateUserExtensionStatus(info.id, info.error)

