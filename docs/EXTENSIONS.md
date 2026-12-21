# Local UI extensions

Fusion Studio can load small, manually installed Python UI extensions. They are
optional and **disabled in a fresh profile**. There is no marketplace, automatic
download, or extension bundled by default.

## Install and enable

Open **File → Addons**, choose **Open extensions folder**, and place one folder
per extension in the shown directory (normally
`~/.local/share/fusion-studio/extensions/`). Then reopen Addons to discover it.
Review its files and source before enabling it. Enabling runs Python code with
the same access to files, network, and processes as Fusion Studio; extensions
are **not sandboxed**. Fusion Studio records approval for the exact manifest and
entry-point contents. Changed files require a new review and are not restored as
enabled at startup. Disabling closes windows returned through the extension API,
runs registered cleanup and `unregister`, and removes its menu actions.

## Minimal extension

Create `hello-fusion/manifest.json`:

```json
{
  "manifest_version": 1,
  "id": "hello-fusion",
  "name": "Hello Fusion",
  "version": "1.0.0",
  "api_version": 1,
  "entry_point": "extension.py",
  "description": "A small example window."
}
```

Create `hello-fusion/extension.py`:

```python
from PyQt5.QtWidgets import QLabel, QDialog, QVBoxLayout


def register(context):
    def open_window():
        window = QDialog()
        window.setWindowTitle("Hello Fusion")
        layout = QVBoxLayout(window)
        layout.addWidget(QLabel("Hello from a local extension."))
        return window

    context.add_action("Hello Fusion", open_window)
    context.on_unload(lambda: print("Hello Fusion unloaded"))


def unregister(context):
    pass
```

This API is intentionally small and versioned. `register(context)` is required;
`unregister(context)` is optional. `context.add_action(label, callback)` adds an
item to the **Extensions** menu. Its callback may return a `QWidget` to have it
shown and closed when the extension is disabled, or return `None`. Callback
exceptions are reported in Addons. `context.on_unload(callback)` registers
cleanup code. Only resources created through these host hooks can be cleaned up
reliably; an extension that starts its own threads, timers, windows, or child
processes must stop them itself. Keep callbacks short and move expensive work
off the GUI thread.

## Manifest and compatibility rules

- One immediate subfolder and one regular `.py` entry point per extension.
- IDs use lowercase letters, digits, `_` and `-`; do not reuse a built-in ID.
- Manifest version and API version are both currently `1`.
- The entry point must be a regular file directly in the extension directory;
  symlinked files, path traversal, duplicate IDs, unknown fields, malformed
  manifests, and oversized manifests are rejected.
- The loader imports by its validated absolute file path and does not add the
  extension folder to `sys.path`. Keep the example self-contained; import normal
  installed Python libraries only when you have documented the dependency.
- Extensions should not edit `.fusion` project files or depend on private
  Fusion Studio internals. No project serialization or stable extension data
  API is provided yet.
- Extension enablement is stored separately under the
  `userExtensions/<id>/` settings namespace and cannot shadow built-in addon
  preferences.

## Authoring and testing

Test against the Fusion Studio version and API version in the manifest. Verify
that enabling registers the expected menu action, disabling closes the returned
window and runs cleanup once, and enabling again starts a fresh module instance.
Also test malformed manifests, duplicate IDs, missing files, and entry-point
symlinks. Keep extension files in the user data folder rather than the
application installation so application updates do not remove them.

Extensions are a convenience interface, **not a trust boundary**. Only install
code you trust. Review source changes before re-enabling an updated extension.

## Bundled example: Studio Mix View

`extensions/studio-mix-view/` in the Fusion Studio repository is a complete,
working example extension, not an installed/enabled default. It is **off**
until you copy its folder into your extensions directory yourself, the same
as any other extension:

```
cp -r extensions/studio-mix-view ~/.local/share/fusion-studio/extensions/
```

Then open **File → Addons**, review it, and enable it as usual. Once enabled
it adds one **Open Studio Mix View** action: a two-deck console for loading
two tracks side by side and comparing their BPM and Camelot key before you
build a transition on the Timeline. It reads files only when you choose them
through its own "Load track…" buttons, using the same `engine.analyze()`
ffprobe-based analysis the rest of Fusion Studio uses -- no project access,
no private Studio internals, no new dependency. The crossfader shown is a
layout element only; playback and mixing stay on the Timeline.
