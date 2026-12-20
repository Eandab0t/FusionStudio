# Professional Frontend V2 integration

The baseline is modular UI commit `cc8560c`. V2's `app.py`, `design_system.py`, `data.py`, logo asset, backend contract and supplied screen renders were reviewed. The Python prototype has working Qt presentation, static vector glyphs, widget interactions and list reordering. Its source data, waveform drawings, FFT, alignment, job progress and export were illustrative. Production uses the existing project, cache, engine and logo. No prototype project data is imported. The shared palette and glyph paths are in `ui_design.py`. Optional theme files remain data-only.

## Implemented

- The Studio workspace uses a 66 logical pixel navigation rail and native splitters around the real cached waveform timeline. The library and inspector hide independently. The profile and the last panel geometry are stored in QSettings. Workspace → Timeline Focus remains available through the existing layout picker. Clipboard, export, keyboard shortcuts and the Desktop menus remain wired to production handlers.
- Beat Lab uses the existing pad banks, sample cache, sequencer, Jam, pattern playback and linked Studio clips. Its song arrangement stores linked A–F take blocks on non-overlapping bar tracks, with bar snapping, move, resize, duplicate, delete, loop markers, undo/redo, preview and send-to-timeline rendering. The additive arrangement is serialized inside existing project pattern data and can be included in `.fskit` files. Individual takes remain limited to 16 bars; song timelines are capped at 32 bars to bound the existing in-memory renderer.
- Beat Alignment compares two actual clip envelopes and their computed beat positions. Match tempo, align beat/downbeat, halve/double source BPM, nudge milliseconds, compare timing before/after, audition a loop, reset and apply through undo history. Its readout samples grid offsets at up to three bars of overlap. Source BPM/first beat and short edge fades remain editable in the normal Studio inspector.
- Audio Visualizer is off by default and enabled under Settings → Extensions. Its namespaced key is `extensions/visualizer/enabled`. It previews six styles using bounded PCM snapshots from the existing SDL output, a small real FFT and RMS amplitude. Shape/color/background/overlay controls affect preview. Its timer runs during visible playback only. FFmpeg independently renders MP4 spectrum or waveform video with the production mix audio, bounded-memory filters and cancellable export. It starts video and audio at zero timestamps and uses the same target duration.
- Media Library, Settings, and the Visualizer have separate entry points. Downloads and software extensions retain separate tabs in the existing lazy, modeless Manager and have direct navigation actions.

## Pending and limitations

- Beat Lab arrangement blocks currently snap and resize in whole bars; free-edge mouse handles and looped-section-only audition are not implemented. Loop markers are saved and shown, but preview/export still render the full song. The song cap is 32 bars, and takes remain at the legacy 16-bar limit.
- Alignment currently uses constant-tempo estimates and cached peak envelopes. It has no separate transient extraction, variable-tempo maps, warp markers or independent metronome. Divergent live tempos can drift. Editing source BPM/downbeat manually and auditing multiple grid offsets helps diagnose drift but does not warp the source.
- MP4 export currently offers two real FFmpeg renderers. The other four preview styles, preset thumbnail gallery, preview text/logo, background and transforms are not reproduced in video.
- Software Extensions and Downloads share the existing Manager shell. No third-party runtime loader or marketplace is introduced.

## Verify

```sh
scripts/check.sh
QT_SCALE_FACTOR=1.25 PYTHONPATH=. /usr/bin/python3 tests/frontend_v2.py
scripts/build.sh
PYTHONPATH=. /usr/bin/python3 scripts/bench.py /tmp/fusion-v2-desktop
QT_QPA_PLATFORM=offscreen SDL_AUDIODRIVER=dummy PYTHONPATH=. /usr/bin/python3 experiments/bench_timeline_paint.py
```

To capture the actual application at 1280×720 and 1366×768, set `FUSION_V2_CAPTURES` to an existing directory when running `tests/frontend_v2.py`. The fixture audio is generated at runtime. No source media is included in the application or screenshots. Tests cover the actual export dialog, project reload, snapping, Beat Lab undo, the disabled extension state, real PCM-driven preview and duration-checked MP4s. Debian CI builds, installs and removes the package.

Physical Surface touch, display scaling, battery, sustained thermals and physical audio output remain unverified. The headless playback probe uses SDL dummy output.

### Matched workstation probes

Offscreen Qt, dummy SDL and generated two-track fixture on the Intel Xeon Platinum 8573C development host. One run per checkout, same benchmark commands and settings. Paint probe uses its separate fixed 67-clip synthetic fixture. CPU is percent of one logical core, RSS is summed across the process tree, and seek timing measures the synchronous UI handler. The results are snapshots, with no physical power measurement.

| Metric | Modular baseline | V2 |
|---|---:|---:|
| Startup to shown | 283 ms | 243 ms |
| Idle peak RSS | 117.5 MB | 118.0 MB |
| Playback peak RSS | 157.4 MB | 158.1 MB |
| Idle CPU | 0.0% | 0.0% |
| Two-track playback CPU | 22.97% | 16.12% |
| Seek handler median | 1.66 ms | 1.72 ms |
| Full timeline paint median / p95 | 12.59 / 14.01 ms | 11.24 / 11.96 ms |
| Narrow playhead paint median / p95 | 0.61 / 0.84 ms | 0.54 / 0.77 ms |
| Observed queue underruns | 0 | 0 |

The lower playback CPU in the one run is not evidence of a sustained CPU or battery improvement. The visualizer was inactive for these measurements.
