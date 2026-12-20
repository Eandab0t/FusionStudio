# Alpha 8 candidate · private sample kits and audio-path verification

Baseline: GitHub `main` at `8e994b7874b7114011ca8eaac98f46cfb868064c` (Alpha 7). The validated Alpha 8 candidate is now on `main` as `982b280fb4d4968774aa27f7442d669d4030b58e`.

## What changed

- Beat Lab imports and exports `.fskit` ZIP kits using the existing sampler and renderer. The stdlib-only archive layer validates paths, links, file count/size/ratio, referenced samples, WAV signatures, bank/pad IDs, and pattern events before extraction. Samples are cached by SHA-256; no second sampler or audio engine was added.
- The private kit builder uses a user-supplied local source and writes the derived archive outside the repository. It creates three tempo-labeled banks, 16 pad roles per bank, six editable patterns, source-range metadata, and does not bundle the source recording in Fusion Studio.
- Kit WAVs preserve the MP3-decoded stereo float samples, sample rate, and dynamics. Only 3 ms edge fades are applied to the four unclassified transient candidates per bank. No pad is claimed to be a clean kick or snare isolation.

## Independent audit verification

- Baseline test run: `41` tests, `41` passed, `2` skipped for a verified local `yt-dlp`; the same skips are documented in the audit logs.
- Baseline offscreen run: all ten UI scripts completed successfully, including transport, alignment, Beat Lab sampler, media manager, workspace, and diagnostics checks.
- One low-risk audit improvement was applied: `scripts/check.sh` now fails early with a PyQt5 ABI hint if its fixed Debian interpreter cannot import `PyQt5.sip`.
- The audit archive's test/package logs match those two counts, but are evidence from its Ubuntu 24.04 2-core runner, not the Surface. The current environment is Debian 13 amd64.
- The audit's 41.7 ms median / 128.4 ms max graph-start result is not accepted as a Surface measurement. A same-command 20-run check here measured 108.96 ms median, 89.91 ms minimum, and 212.76 ms maximum from process start to the first 4096 PCM bytes. It used a generated two-second 220 Hz WAV and Fusion's `graph()` command. This differs from the audit host and is not evidence of a regression or Surface latency.
- One synthetic whole-app run pair ran at 1280×720 with two 24-second tracks. Baseline/current: startup 0.413/0.281 s; idle peak process-tree RSS 118.1/118.1 MB and CPU 0/0%; playback peak RSS 157.9/157.9 MB, CPU 28.99/25.58%, median seek handler 1.61/1.62 ms, and zero queue starvations in both. Timeline paint medians were 21.721 ms (baseline) and 22.911 ms (candidate) for 200 synthetic clips. This is a single pair of runs with workload variance; it does not establish a performance gain or regression. The current change does not modify the audio path.
- The supplied transition recommender is a CLI ranking prototype, not a production UI integration. Its ranking overlaps existing Automix tempo/Camelot ordering and transition limits, so it was not duplicated.

## Playback investigation

The existing preview uses a persistent SDL2 output queue and one FFmpeg producer per active graph. `Studio.changed()` already restarts a single-shot timer at 90 ms (180 ms in Eco mode); repeated edits inside that window are coalesced. `Playback.replace()` keeps already queued PCM, closes the current FFmpeg producer asynchronously, and starts a new graph at the queued cursor. This means a second debounce would duplicate current behavior. The known cost is process start plus filter-graph initialization; the queue can continue playing old settings until new PCM is ready.

This increment does not replace the preview/export engine, change project serialization, or claim an audio-quality or battery improvement. A native persistent graph was not prototyped: the measured target so far is subprocess graph construction, not a Python DSP hot loop, and a native filter-graph replacement would require a separately scoped libavfilter prototype and matched output tests. No C++/Rust dependency or rewrite is justified by the current evidence.

## Issue #40 · preview quality and cursor audition

Settings → Performance now exposes **Preview quality** and **Scrub audio while dragging the playhead**. Battery Saver selects Low, Balanced keeps the existing 44.1 kHz preview path, and High selects quality-focused Rubber Band options for stretched preview audio. Low processes the graph at 22.05 kHz and resamples to the normal 44.1 kHz playback output. Older preferences default to Balanced. A manual quality choice is saved independently and survives restart. The setting is only passed to live `Playback` graphs; offline export continues to use the existing quality path and ignores preview preferences.

Playhead audio audition is off by default. When enabled, pointer updates are coalesced, preview ticks are spaced by at least 400 ms, and each tick renders at most 240 ms. The UI tooltip describes this as coarse preview-position ticks; it is not continuous low-latency scrubbing. A tick waits for the prior preview to drain before opening another FFmpeg graph. On release, the cursor remains at the final position and transport resumes only if it was already playing before the drag.

### Local synthetic workload check

Six runs per quality used the same generated 24-second, 44.1 kHz sine WAV, 1.2× Rubber Band stretch, and FFmpeg null output. On this Debian 13 container, Intel Xeon Platinum 8573C, FFmpeg 7.1.6, median wall / child CPU seconds were: Low 0.648 / 0.697; Balanced 1.105 / 1.147; High 0.871 / 0.922. The Low workload used about 39% less child CPU time than Balanced in this run. This synthetic result is specific to this host and workload; it does not establish Surface Pro 7 battery, thermal, or playback improvements. The one-second synthetic preview ticks and settings persistence also passed the offscreen 1280×720 UI workflow. No physical target-hardware measurement was available.

## Source analysis and private kit

Input stream: 143.1975 seconds, MP3, stereo, 44.1 kHz; ID3 title/artist are `31 Types of The Amen Break (Part 1)` / `Keglton`. Full-file analysis estimates 140.19 BPM at confidence 0.19 and no key. That estimate is explicitly low-confidence and does not describe the full recording's local pulse.

Selected local windows using Fusion's existing 100 Hz onset-envelope estimator:

| Bank | Analysis window | Selected start | Local BPM | Confidence | Material |
|---|---:|---:|---:|---:|---|
| A | 8–18 s | 8.100 s | 140 | 0.18 | transient candidates, one-beat chops, half-bar, one-bar and two-bar excerpts |
| B | 44–54 s | 44.240 s | 171 | 0.29 | same pad roles from a different tempo region |
| C | 100–110 s | 100.020 s | 140 | 0.28 | alternate phrase at a similar pulse |

Loop lengths follow each local tempo in 4/4: half bar = `120 / BPM` seconds, one bar = `240 / BPM`, two bars = `480 / BPM`. Source boundaries are stored per pad. The three windows are useful candidates, not a transcription of all 31 advertised variations. There was no human audition in this headless environment; listening and pad-by-pad musical labeling remain required.

The archive's attribution states the supplied source and uploader metadata. The user authorized private use; broader redistribution permission remains undocumented. The `.fskit` archive is separate from the public repository and Debian package. It contains 48 assigned pads, six patterns (classic jungle, DnB, syncopated breaks, chopped fill, breakcore edits, reverse variation), and one copy of each unique derived WAV.

## Validation and release limits

The portable-kit tests cover round-trip metadata/patterns, duplicate sample reuse, missing members, and traversal. All six private starter patterns rendered through Beat Lab with expected output frame counts. The Alpha 8 package was built as `0.1.0~alpha8`; its extracted app stayed running under an offscreen three-second smoke run, and the packaged `kitpack` module imported successfully. The full suite passed after the change (43 tests: 41 passed, 2 skipped; all ten offscreen scripts passed). Surface playback latency, CPU, power, thermal behavior, and human listening are not verifiable from this workspace.
