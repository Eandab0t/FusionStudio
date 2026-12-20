# Modular UI integration

This branch is based on main export hotfix `0b2faaa`. GitHub had no Claude design branch or design PR when this handoff was prepared. Merge the approved design into this branch and re-run its checks before merging to main.

## Ownership and integration points

- `Studio` owns project state, transport, menu commands, shortcut dispatch and layout presets. Its page stack retains the existing timeline, inspector and library. Library mode expands the same library widget, so selection and search stay intact. Beat Lab is built on first use, stops preview when leaving, and is discarded on close or project change.
- `ui_settings.py` builds native inline settings tabs. It writes through the established QSettings keys and Studio callbacks. The shared stylesheet and existing timeline paint path are the design integration seams. Keep project or audio logic out of design components. The supplied logo replaces the runtime and packaged launcher icons.
- The downloader, converter and optional-tool worker queue stay in the existing modeless Manager, created only on first use. Prefabs opens modeless from the library. Pad assignment retains its existing contextual dialog. File pickers, confirmations and editable detail dialogs still use Qt's native dialog flow.
- Keep Qt Widgets and the rasterized waveform cache. The change adds no timers, transparent layers, audio dependencies or project migrations. When the editor is obscured by another workspace, its audio queue still pumps during playback and its visual tick is skipped.

## Register an extension view

During Studio construction, before Settings is first opened, call:

```python
studio.register_ui_extension("my-addon", "My addon", open_view, "myExtensionEnabled")
```

Use a stable ID, a label, a zero-argument UI opener and an optional legacy QSettings key. The canonical key is `addons/<id>/enabled`. The opener checks enablement and constructs its view on demand. The Extensions hub reads the registry for its controls. Declare any sidebar entry with an existing icon and keep heavy dependencies behind a real installer. Existing installer and removal actions continue through Manager. Registration is for trusted application code and does not discover or execute third-party Python.

An appearance extension is a JSON file up to 4 KiB. Its schema is `{"accent":"#A38BFF","icon":"mark.png"}`. The icon is optional and must be a PNG beside the definition, up to 1 MiB and 512 × 512 pixels. Settings → Appearance applies and resets the theme. Invalid or missing themes fall back to the stored accent and built-in icon. Themes have no executable code or custom stylesheet.

## Verification

Use `scripts/check.sh`, `QT_SCALE_FACTOR=1.25 PYTHONPATH=. /usr/bin/python3 tests/workspace_ui.py`, then `scripts/build.sh`. CI installs and removes the resulting Debian package. For paired desktop and paint probes run each command from an isolated checkout with the same configuration.

```sh
PYTHONPATH=. /usr/bin/python3 scripts/bench.py /tmp/fusion-ui-run
QT_QPA_PLATFORM=offscreen SDL_AUDIODRIVER=dummy PYTHONPATH=. /usr/bin/python3 experiments/bench_timeline_paint.py
```

On the Surface, verify touch targets and scrolling in Studio and Beat Lab at the actual display scale. Compare playback, warm paint, startup, and process-tree RSS at the same zoom and preview profile. Offscreen Qt and dummy SDL establish basic layout and queue behavior. Physical touch, audio, power and thermal behavior require hardware.

### Development workstation comparison

Offscreen Qt on x86-64 Linux with an Intel Xeon Platinum 8573C and dummy SDL. No physical Surface was connected. One initial two-track run per checkout measured startup at 0.553 → 0.346 s, idle peak process-tree RSS at 115.2 → 117.5 MB, playback peak RSS at 154.7 → 157.0 MB, and zero underruns in both runs. Those single-run values are directional. They do not establish a startup improvement or quantify Surface battery impact.

Three interleaved runs used identical layout and paint probes. Layout values are medians of warm samples with the window alternating between 1280×720 and 1366×768 and a separate alternating-accent run. Paint values are medians of the three reported run medians or p95 values.

| Workload | Main | Modular branch |
|---|---:|---:|
| Visible window resize median | 16.06 ms | 10.00 ms |
| Accent stylesheet application median | 67.27 ms | 37.17 ms |
| Full timeline paint median / p95 | 21.34 / 30.20 ms | 20.84 / 24.60 ms |
| Narrow playhead strip median / p95 | 0.77 / 1.36 ms | 0.77 / 2.70 ms |

Narrow-strip p95 varied across runs (0.82–3.69 ms on main, 1.23–3.31 ms on the branch). The timeline's paint implementation was unchanged. Re-run the existing paint probe and the layout probe below after the visual design lands.

```sh
QT_QPA_PLATFORM=offscreen PYTHONPATH=. /usr/bin/python3 experiments/bench_workspace_layout.py
```
