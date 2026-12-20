# Fusion Studio 0.1.0~alpha9 candidate

## Candidate scope

This is an unpublished evaluation candidate on `release/alpha9-polish`, based on local commit `5e7a23b` (which includes the preceding editable-beat-map slice). It combines that slice with a measured native-Qt visual polish pass. It is not merged into `main` and has not been published.

- Beat Alignment stores validated per-clip source-time / musical-beat anchors and confidence. Existing clips without a map still derive the familiar constant-BPM grid from BPM and first-beat offset.
- Users can add anchors at the view center, edit anchor time/beat values, remove redundant anchors, and set an anchor as beat zero. Setting the downbeat also updates the legacy first-beat offset. The edit goes through the normal project undo stack.
- Waveforms display the map and Beat Alignment reports offsets at shared beats. The map is not yet consumed by preview or export; variable-tempo audio correction is **not implemented**.
- The graphite UI stylesheet now uses the shared design tokens directly and defines consistent focus, selected, disabled, list, slider, splitter, menu, and primary-action states. There are no animation, GPU, or new-library dependencies.
- The clip inspector now shrinks within the compact layout rather than forcing a horizontal scroll bar. At 1280×720 the principal controls remain accessible; the inspector can still be vertically scrolled.

## Screenshots

The screenshots are generated from the actual Qt application and synthetic fixture audio. They contain no personal music.

| State | Capture |
|---|---|
| Before visual polish, 1280×720 | [alpha9-before-1280x720.png](bench/alpha9-before-1280x720.png) |
| Candidate Studio, 1280×720 | [alpha9-studio-1280x720.png](bench/alpha9-studio-1280x720.png) |
| Candidate Studio, 1366×768 | [alpha9-studio-1366x768.png](bench/alpha9-studio-1366x768.png) |
| Candidate Studio at 125% scaling | [alpha9-studio-1280x720-125pct.png](bench/alpha9-studio-1280x720-125pct.png) |
| Beat Lab | [alpha9-beat-lab.png](bench/alpha9-beat-lab.png) |
| Beat Alignment | [alpha9-alignment.png](bench/alpha9-alignment.png) |
| Visualizer | [alpha9-visualizer.png](bench/alpha9-visualizer.png) |

## Matched performance probe

The existing `scripts/bench.py` workload was run three times on the same managed x86-64 Linux environment, with the same generated two-track 24-second sources, offscreen Qt, SDL dummy output, and 1280×720 / 1366×768 layouts. Process-tree resource usage is measured. The environment does not expose a battery device or CPU frequency policy, and CPU topology could not be read; these are not Surface Pro 7 measurements.

| Metric | Baseline `5e7a23b` median (range) | Alpha 9 candidate median (range) |
|---|---:|---:|
| Warm startup | 275 ms (272–494) | 295 ms (280–296) |
| Idle peak process-tree RSS | 117.9 MB (117.8–118.4) | 117.9 MB (117.7–118.0) |
| Two-track playback peak RSS | 157.9 MB (157.3–158.7) | 157.4 MB (157.4–157.8) |
| Idle CPU, one core | 0.0% (0–0) | 0.0% (0–0) |
| Playback CPU, one core | 25.89% (25.49–26.73) | 27.17% (25.73–37.36) |
| Seek handler median | 2.00 ms (1.56–2.20) | 2.39 ms (1.82–3.14) |
| Queue underruns | 0 in all runs | 0 in all runs |

The candidate probes do not show a reliable CPU, latency, memory, or startup improvement; playback CPU varied substantially in one run. The visual pass changes presentation and compact inspector sizing, not DSP or the playback loop. No battery savings or thermal improvement are claimed.

## Recode assessment

Keep the current Python/Qt interface, FFmpeg and Rubber Band processing, NumPy analysis, and SDL output. `docs/NATIVE_PERFORMANCE.md` records a measured beat-marker experiment where the compiled C++ bridge was slower than Python once bridge dispatch and Qt line-object construction were included. This alpha's matched probe also offers no reason to migrate. Revisit only if timestamp-aligned diagnostics identify a hot path and a bounded prototype improves both that kernel and end-to-end workload measurements without changing audio correctness.

## Validation

- `tests/test_beatmap.py`: legacy-grid mapping, piecewise interpolation and inversion, malformed-map rejection, old-project migration, and map save/reopen round-trip.
- `tests/test_smart_sync_ui.py`: manual anchor placement, downbeat update, map reopen, undo behavior, and unchanged reference clip.
- `tests/frontend_v2.py`: actual Qt Studio, Beat Lab, alignment, and audio-reactive visualizer workflows. Captures were made at 1280×720, 1366×768, and 125% scaling.
- `sh scripts/check.sh`: **55 passed, 2 skipped** (the two skips require a locally verified yt-dlp wheel); all included offscreen workflows passed.
- `tests/frontend_v2.py` passed again at default and `QT_SCALE_FACTOR=1.25`; the regression check confirms the selected-clip inspector has no horizontal overflow at 1280×720.
- `sh scripts/build.sh` produced `fusion-studio_0.1.0-alpha9_amd64.deb` (113 KiB, amd64, version `0.1.0~alpha9`). The extracted package opened the Qt application for a 1.5-second offscreen smoke run. This did not perform an APT install on a Debian laptop.
- Candidate package SHA-256: `d3c5f55d66d095d4dd3847d791a7f92b830d2e7678971456501acdfc4c7154af`.

Physical Surface Pro 7 battery/AC performance, sustained thermals, touchscreen operation, physical audio latency, and audible variable-tempo synchronization remain unverified.
