# FusionStudio recode: one-page summary and decisions

**Status:** draft for Eandab0t, 20 December 2026. **Baseline:** `main` at `4b45db6`. This branch contains documents only; no app code, issue branch or uncommitted UI work was touched.

## Next step and decisions (short)

**Do next**
1. Fix the data-safety set first: **#32–#35** (migration backup without hard links, two relink bugs, clipboard after New/Open). Add #8 (filename-first identity) and #37 (inspector overflow) to the same must-pass list.
2. Approve a **persistent Rust audio core + Qt 6 Widgets shell** prototype. It must play 8 overlapping tracks while accepting edits, with no FFmpeg graph restart.
3. Port the **v1/v2 → v3 migration tests** from the current app before writing the new project writer. Migrate old `.fusion` projects; never rewrite them on open.
4. Ship beta.1 as the **core editor only** on Windows and Linux. Beat Lab, stems, visualizer, Prefabs and the downloader stay optional under **Tools** and out of the beta gate.
5. Apply the UI direction as part of the recode: one primary action, filename-first library, 300 px inspector at 1280 × 720, icon + text default, and separate Settings / Performance / Extensions hubs.

**Needs Eandab0t's decision**
- **Stack and licence:** Rust core + Qt 6 Widgets (recommended), all-C++ with Qt 6, or pure-Rust UI; keep GPL-3.0-only and reject JUCE/Tracktion as-is?
- **Extension trust:** sandboxed/out-of-process extensions, or trusted local code? Included optional tools under **Tools** instead of the **Extensions** hub?
- **Beta packages:** Windows installer + portable, Linux `.deb` and/or AppImage; Windows code-signing certificate or no signing for beta?
- **Media helper:** may beta bundle a verified FFmpeg/LAME helper for MP3 and unsupported formats?
- **Hardware gate:** is the 8 GB Surface Pro 7 i5 the only mandatory performance target, or must 4 GB and Windows 10 pass too?
- **Public name:** is "FusionStudio" staying for beta, given the documented Blackmagic Fusion Studio naming collision?

---

## The three documents

| Document | What it answers |
|---|---|
| [1. Research notes](01-research-notes.md) | What casual DJs need, what Mixxx/Serato/rekordbox/Traktor/VirtualDJ/DJ.Studio/Ableton/Audacity do well, and what every relevant FusionStudio issue (#5–#8, #32–#46) means for beta. |
| [2. Recode draft](02-recode-draft.md) | Five architecture options, the recommended persistent Rust core + Qt 6 UI, cloud measurements, migration, cache layout with original filenames, empty-on-install extensions, and beta scope. |
| [3. UI polish and space plan](03-ui-polish-space-plan.md) | A concrete 1280 × 720 layout, labels, palette roles, icon and colour modes, and the Settings / Performance / Extensions hubs. |

---

## Headline recommendation

**A persistent Rust audio core behind a small C ABI, with a Qt 6 Widgets C++ UI.** The core owns decode, FFT/beat analysis, PCM cache, mixing, time stretch and export on Windows and Linux. The audio thread reads an immutable clip schedule and never waits for a process or a filter graph. Ordinary edits change a target or publish a new schedule and crossfade; they do not restart FFmpeg. Qt 6 gives native tables, dialogs, keyboard access and touch on both systems. This gives the best expected performance per watt on the fanless Surface; the advantage is an engineering expectation until the prototype is measured on the Surface.

**Not recommended:** continuing to polish the current Python/PyQt5 + FFmpeg-subprocess engine as the beta target. It is a useful baseline and migration reference, but its edit path restarts the graph and its build is Linux-only. Tauri/WebView was rejected for the fanless target because of webview memory and compositing cost; pure-Rust UI is the fallback if Qt deployment or licensing fails.

---

## Measured numbers (Linux cloud VM, 20 December 2026)

**These are cloud numbers, not Surface numbers.** Host: 2 logical CPUs, 3.8 GiB RAM, Ubuntu 24.04.5, Python 3.12.3, PyQt5 5.15, NumPy 2.5.5, FFmpeg 7.0.2-static, offscreen Qt and SDL dummy output. No screen, battery, thermal sensor or audio device was available. Synthetic audio only. Full method and caveats are in [the recode draft](02-recode-draft.md#3-measured-baseline-linux-cloud-vm).

| What was measured | Result |
|---|---|
| Cold process start → window shown, official bench, default / Eco | **0.460 s** / **0.576 s** (median of 3 runs) |
| Idle process-tree RSS, official bench (includes two window grabs) | **137.2 MB** |
| Idle process-tree RSS, no-grab harness | **80.8 MB** |
| Playback RSS, two tracks, default / Eco | **157.8 MB** / **157.8 MB** |
| Playback CPU, one core, two tracks, default / Eco | **9.14%** / **7.93%** |
| Median seek-handler call, default / Eco | **1.76 ms** / **1.95 ms** |
| Loaded tracks, no playback | 80.8 MB idle → **87.0 MB** with 8 loaded (+0.77 MB per track) |
| Playback peak RSS with 1 / 2 / 4 / 8 overlapping tracks | 103.7 / 106.1 / 111.9 / **118.8 MB** |
| Playback CPU with 1 / 2 / 4 / 8 overlapping tracks | 18.7 / 19.1 / 18.5 / 21.7% of one core |
| Queue underruns in all short playback runs | **0** |
| Timeline repaint, 200 synthetic clips at 1280 × 720 | **8.495 ms** median (8.236–8.688 across 3 runs) |
| Timeline repaint, 67 clips | 4.538 ms median / 8.614 ms p95; narrow playhead strip 0.585 ms |
| Window resize / full accent stylesheet reapply | 3.117 ms / **35.26 ms** |
| Decode 180 s, 320 kbps MP3 → 44.1 kHz stereo float | **0.296 s** wall; 0.422 s CPU (142.8% of one core); 18.5 MB peak |
| Analyse the same 180 s MP3, cold cache | **0.496 s** wall; 0.926 s total CPU (186–195% of one core); 39.6 MB peak, analysis process only |
| Preview graph start to first PCM, 2 tracks unity / 8 tracks unity | **47.0 ms** / **201.8 ms** median (p95 56.8 / 246.6 ms) |
| Preview graph start, 2 tracks time-stretched / 8 tracks stretched + FX | **622.3 ms** / **830.1 ms** median (p95 644.0 / 930.3 ms) |

**The key comparison:** the preview queue holds **250 ms**, but a stretched preview graph takes **622–830 ms** to produce its first PCM after an edit. The current code also keeps the queue and starts a fresh FFmpeg process for every debounced edit. That is the strongest measured reason to replace the preview engine before beta. No listening test or physical dropout measurement was possible here; the finding is a timing result.

**Provisional Surface gates (not measured):** cold start ≤2.0 s; idle working set ≤150 MB; two-track playback ≤300 MB; playback CPU ≤5% of one core; edit-to-audio p95 ≤100 ms with 8 tracks; zero dropouts in a 60-minute battery session; timeline p95 ≤14 ms at 1280 × 720. No Surface battery runtime, wattage or temperature is predicted.

---

## What beta.1 should contain

- Windows 11 x64 and Linux x86-64 builds; no `/usr/bin` helper assumptions.
- Local import (WAV, MP3, FLAC, AIFF, AAC/M4A, OGG/Vorbis after validation), filename-first library, missing-file relink.
- Timeline editing with undo/redo and recovery; beat-grid correction, backing track, Sync, transitions, gain keyframes, Sample Mode and the validated effects.
- Persistent playback: immediate live edits, device selection, Audio load and peak meter, Battery saver and Balanced profiles.
- WAV/FLAC/MP3 export with range choice, no overwrite, loudness/true-peak check and cancel.
- v1/v2 → v3 migration with verified copy backups and original-filename cache metadata.
- 1280 × 720 console layout, clear labels, Icons + text default, and the three hubs.
- Empty Extensions hub on a fresh profile; no bundled third-party extension or media.

**After beta.1 / behind Tools:** stem separation, downloader, Beat Lab, Smart Sync proposals and warp maps, Visualizer/video, Prefabs catalog, marketplace, controllers/MIDI, VST/AU and cloud features.

---

## What is not proven

- No Surface Pro 7 test was possible: no battery, thermal, throttling or Windows WASAPI result.
- No Windows build or installer was made or tested.
- No rewrite option was prototyped or benchmarked; option ratings are architecture judgement plus the measured baseline.
- Synthetic audio only: no claim about tempo/key accuracy, stretch quality or listening on real music.
- No casual-DJ usability session was run. The UI plan's checks still need a person looking at fresh 1280 × 720 captures with real fonts and tracks.

---

## Source highlights

- Repository and issues: [Eandab0t/FusionStudio](https://github.com/Eandab0t/FusionStudio); issues [#5](https://github.com/Eandab0t/FusionStudio/issues/5)–[#8](https://github.com/Eandab0t/FusionStudio/issues/8), [#32](https://github.com/Eandab0t/FusionStudio/issues/32)–[#46](https://github.com/Eandab0t/FusionStudio/issues/46).
- Surface: [Microsoft fact sheet](https://news.microsoft.com/wp-content/uploads/prod/sites/562/2019/10/Surface-Pro-7-fact-sheet-10-3.pdf), [PC Watch fanless report](https://pc.watch.impress.co.jp/docs/news/1210819.html).
- Platform and licensing: [Qt 6 supported platforms](https://doc.qt.io/qt-6/supported-platforms.html), [Qt licensing](https://doc.qt.io/qt-6/licensing.html), [cpal](https://github.com/RustAudio/cpal), [Symphonia](https://github.com/pdeljanov/Symphonia), [Signalsmith Stretch](https://github.com/Signalsmith-Audio/signalsmith-stretch), [JUCE licence](https://github.com/juce-framework/JUCE/blob/master/LICENSE.md).
- Product references: [Mixxx manual](https://manual.mixxx.org/2.7/en/chapters/getting_started), [Serato Preparing Your Files](https://support.serato.com/hc/en-us/articles/360000067436-Preparing-Your-Files), [DJ.Studio system requirements](https://help.dj.studio/en/articles/8121152-dj-studio-system-requirements), [Ableton CPU meter](https://help.ableton.com/hc/en-us/articles/360019151379-Live-s-CPU-Meter).
