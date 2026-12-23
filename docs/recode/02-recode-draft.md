# FusionStudio recode draft

**Status:** architecture draft for discussion only, 20 December 2026. No rewrite code was started. **Baseline:** current Python/PyQt5 app at `4b45db6`; proposed rewrite target is a native Windows and Linux application with old projects migrated.

## Next step and decisions (short)

**Do next**
- Approve a **vertical prototype first**, not a full rewrite: persistent Rust audio core + Qt 6 Widgets shell, one project format, 8 overlapping tracks, live edit while playing, one WAV/MP3 import path and one export. Measure it on the Surface before porting features.
- Freeze the **beta surface** now: import, edit, grid correction, Sync, transitions, gain automation, playback, export, migration. Move Beat Lab, stems, visualizer, Prefabs and downloader behind optional tools for later.
- Write the v1/v2 → v3 migration fixtures from the current app **before** the new project writer. The migration is the highest-risk part of a recode.

**Needs Eandab0t's decision**
- **Stack:** Rust core with a Qt 6 Widgets UI (recommended), all-C++ with Qt 6, or a pure-Rust UI.
- **Licensing:** confirm the project stays **GPL-3.0-only**, accepts Qt 6 under LGPLv3/GPLv3, and rejects JUCE/Tracktion unless the licence changes.
- **Extension trust:** sandboxed/out-of-process extensions, or trusted local code loaded into the app. See [extension model](#8-extension-system-empty-on-fresh-install).
- **Beta packages and helpers:** Windows installer choice, Linux AppImage versus `.deb` only, and whether a GPL FFmpeg helper is bundled for MP3 encode and unsupported formats.

**Headline recommendation:** use a **persistent Rust audio core** (decode, FFT, beat analysis, PCM cache, mixing, time stretch, export) behind a small C ABI, with a **Qt 6 Widgets C++ UI** on top. It gives the best expected performance per watt on the fanless Surface: no Python UI loop, no process or filter-graph restart per edit, bounded background workers, and native widgets on both Windows and Linux. This is an expected advantage, not a measured Surface result.

**Contents:** [1 What changes](#1-what-changes-and-what-stays) · [2 Surface limits](#2-surface-constraints-and-design-targets) · [3 Measured baseline](#3-measured-baseline-linux-cloud-vm) · [4 Options compared](#4-architecture-options-compared) · [5 Proposed architecture](#5-proposed-architecture) · [6 File migration](#6-file-migration) · [7 Cache layout](#7-cache-layout) · [8 Extension system](#8-extension-system-empty-on-fresh-install) · [9 Beta scope](#9-beta-scope-that-can-ship-first) · [10 Risks and decisions](#10-risks-unknowns-and-decisions)

---

## 1. What changes and what stays

| Layer | Current app [OBS] | Proposed app |
|---|---|---|
| UI | Python 3, PyQt5, QSS, Qt Widgets | Qt 6 Widgets in C++20; native tables, dialogs, focus and keyboard; cached CPU-painted waveform |
| Core | NumPy analysis, FFmpeg subprocess graph, SDL2 queue | Rust library: decode, analysis, cache, PCM mixer, stretch, export; platform audio via `cpal` |
| Playback edit | Debounced 90/180 ms, then new FFmpeg graph at unsent cursor | Command queue updates an immutable schedule; audio thread keeps running; short crossfade |
| Media tools | `/usr/bin` paths, optional Python/yt-dlp/Demucs installs | Optional tools with in-app installers or bundled helpers; no system-path assumptions |
| Project | `.fusion` JSON schema 2, absolute paths | `.fusion` JSON schema 3 with media identity and display names; migration from v1/v2 |
| Packaging | Debian 13 `.deb` only | Windows x64 and Linux x86-64 packages, built from one source tree |
| Extensions | Hardcoded built-ins, zero enabled on fresh profile | Empty on fresh install; manifest, explicit enable, isolated host, docs |

**Non-negotiable beta behaviour:** old `.fusion` projects open without data loss, source files stay read-only, edits apply while playing without an audio gap, WAV/FLAC export works with no optional tool, and the UI fits 1280×720 with no horizontal inspector scrollbar. **[ASSUME]**

---

## 2. Surface constraints and design targets

| Constraint | Known fact | Design consequence |
|---|---|---|
| CPU | Surface Pro 7 i5: quad-core 10th-gen Core i5-1035G4, 8 threads. **[DOC]** | Treat all four cores as scarce. Cap analysis workers; keep the audio thread single and small; never spin when idle. |
| Cooling | The i3/i5 Surface Pro 7 models are reported as fanless. **[DOC]** | Sustained all-core work heats the chassis and reduces clocks. Analysis, export and stem work must be short bursts or background work the user can pause. A rewrite must not run an FFmpeg graph rebuild per slider move. **[ASSUME]** |
| Memory | 8 GB LPDDR4x in the target unit. Microsoft lists 4/8/16 GB options. **[DOC]** | 8 GB is enough for the editor; the risk is unnecessary copies of decoded audio, stem models and WebView processes. Keep decoded audio bounded per active clip; do not cache whole tracks unpacked. |
| Display and touch | 12.3-inch 2736 × 1824, 3:2, 10-point touch. **[DOC]** | At 200% OS scaling the logical desktop is 1368 × 912 (derived). 1280 × 720 is the lower test floor, not the only target. Touch targets need a separate ≥44 px layout. |
| Battery | Microsoft advertises up to 10.5 hours of typical use. **[DOC]** | That figure says nothing about FusionStudio. Do not quote or promise runtime. Compare energy on the Surface with the same project, brightness and session. **No Surface battery or thermal figures were measured in this pass.** |
| Audio devices | Built-in speakers, 3.5 mm jack, Bluetooth, USB. **[DOC]** | Audio backend must support device selection and sample-rate conversion. SDL2 on Linux and WASAPI on Windows are candidates through one `cpal` abstraction; verify both on hardware. |
| OS | Target: Windows 11 on the Surface and modern Linux (Debian 13/Ubuntu 24.04 baseline). **[ASSUME]** | Use a toolchain that cross-builds cleanly: Rust + CMake/Qt 6, with CI on both systems. |

**Cloud numbers are not Surface numbers.** The test machine below has two shared vCPUs and a bursty cloud scheduler, not a fanless tablet. It has no screen, no battery, no thermal sensor and no physical audio output. Every number in section 3 describes **this VM only**. It cannot be scaled linearly to predict Surface latency, heat or battery life.

---

## 3. Measured baseline (Linux cloud VM)

### 3.1 Environment and method

| Item | Value |
|---|---|
| Host | Linux 7.0.0-38-generic x86_64, Ubuntu 24.04.5, **2 logical CPUs**, 3.8 GiB RAM, no swap |
| Runtime | Python 3.12.3, NumPy 2.5.5, PyQt5 5.15 (pip wheel), SDL2 via `pysdl2-dll` |
| Media tools | FFmpeg/FFprobe 7.0.2-static (GPL build); audio generated in the test |
| Display/audio | `QT_QPA_PLATFORM=offscreen`, `SDL_AUDIODRIVER=dummy`; no compositor, no sound device |
| Repo | `main` at `4b45db6`; no source changes |
| Measurements | 20 December 2026, same VM for all rows |

The VM user had no root, so the runtime libraries were installed in user space. That does not change the app code. Window captures on this VM lacked a working font configuration, so the UI was not visually reviewed from these runs; the layout observations come from source, existing repository captures and the issue measurements.

### 3.2 Startup, idle, playback and seek

`scripts/bench.py` was run three times with the default profile and three times with `FUSION_ECO=1`. CPU is percent of **one** logical core; RSS is the summed process tree, so shared pages can be counted more than once.

| Metric (two 24 s synthetic WAVs, 1280 × 720) | Default median (3 runs) | Eco median (3 runs) |
|---|---:|---:|
| Process start → window shown | **0.460 s** (0.449–0.476) | **0.576 s** (0.548–0.646) |
| Idle peak RSS | **137.2 MB** | **137.2 MB** |
| Idle CPU | 0.00% | 0.00% |
| Playback peak RSS | **157.8 MB** | **157.8 MB** |
| Playback CPU | **9.14%** (9.07–11.40%) | **7.93%** (7.45–9.83%) |
| Median seek-handler call | **1.76 ms** | **1.95 ms** |
| Observed queue underruns | 0 | 0 |

**Read this carefully:** the 137.2 MB "idle" figure includes two full-window `w.grab()` screenshot captures made by `scripts/bench.py` before the idle window. A separate harness without those captures measured **80.8 MB** at idle on the same VM. The no-grab figure is the fairer steady-state baseline. Eco lowered playback CPU in this short sample but increased startup; three runs are not enough to claim a real speed or energy difference.

### 3.3 Memory and CPU with more loaded and active tracks

A separate harness loaded 1, 2, 4 and 8 stereo 24 s WAVs (no window grabs), then overlapped all of them from time 0, played for 1.2 s and sampled for 2.5 s. One run per track count.

| Overlapping tracks | Peak process-tree RSS | Playback CPU, one core | Queue underruns |
|---:|---:|---:|---:|
| 1 | 103.7 MB | 18.7% | 0 |
| 2 | 106.1 MB | 19.1% | 0 |
| 4 | 111.9 MB | 18.5% | 0 |
| 8 | **118.8 MB** | 21.7% | 0 |

Loaded-but-not-playing memory rose from **80.8 MB** idle to **87.0 MB** with 8 tracks loaded: about **0.77 MB per loaded track** for media metadata and cached peak data. Playback adds about **4.75 MB per active track** at 8 tracks over the idle baseline (more at 1–2 tracks because of the fixed FFmpeg/SDL overhead). The process tree stays at two processes: Python plus one FFmpeg process with several inputs. The memory cost is low today; the weakness is the **restart latency on edit**, not steady RSS.

### 3.4 UI frame cost

| Workload (offscreen raster surface) | Median | p95 / range |
|---|---:|---:|
| 200 synthetic clips, full timeline repaint, 0.25 px/s (`scripts/bench_timeline.py`) | **8.495 ms** | 8.236–8.688 ms across 3 runs |
| 67 clips, full timeline repaint (`experiments/bench_timeline_paint.py`) | **4.538 ms** | **8.614 ms** p95 |
| 67 clips, narrow playhead strips only | **0.585 ms** | 0.757 ms median p95 (one run 3.56 ms) |
| Window resize, warm (`experiments/bench_workspace_layout.py`) | **3.117 ms** | 2.939–3.371 ms |
| Apply accent theme (full stylesheet reapply) | **35.26 ms** | 32.981–36.074 ms |

The paint work is not the main bottleneck at this fixture size; **reapplying the whole stylesheet costs more than two 60 Hz frames in one call**. These timings exclude compositor presentation and GPU work. They also do not include the inspector overflow bug (#37) or real fonts.

### 3.5 Decode, analysis and preview graph startup

| Workload | Result |
|---|---|
| **Decode** 180 s, 320 kbps stereo MP3 → 44.1 kHz stereo float PCM, 5 runs | Wall **0.296 s** median (0.182–0.320); CPU **0.422 s** (about **142.8%** of one core); peak RSS **18.5 MB**; roughly 600× real time |
| **Analyse** same 180 s MP3 with cold cache, 3 runs | Wall **0.496 s** median (0.455–0.511); total CPU **0.926 s** (0.886–0.952) across Python/NumPy and FFmpeg; **186–195%** of one core; analysis-process peak RSS **39.6 MB** (excludes the GUI and the FFmpeg child) |
| **Preview graph startup** to first 4096 PCM bytes, 10 reps each, 24 s WAVs | Table below |

| Preview graph | Median | p95 |
|---|---:|---:|
| 2 tracks, unity, no effects | 47.0 ms | 56.8 ms |
| 8 tracks, unity, no effects | **201.8 ms** | **246.6 ms** |
| 2 tracks, Radio FX | 54.0 ms | 62.4 ms |
| 8 tracks, Radio FX | 197.3 ms | 240.6 ms |
| 2 tracks, 1.12× tempo + pitch lock | **622.3 ms** | **644.0 ms** |
| 8 tracks, 1.12× tempo + pitch lock + Radio FX | **830.1 ms** | **930.3 ms** |

The SDL queue holds 250 ms. The last two rows start a new FFmpeg graph at a speed that cannot refill that queue before it drains. Even 8-track unity at p95 sits at 246.6 ms, with no safety margin. On this VM the result is a timing prediction; it still shows why "rebuild the graph on edit" is the wrong foundation for a beta on a slow tablet.

**What this VM does not tell us:** how the Surface's i5-1035G4 compares, how much heat a 60-minute session produces, how many joules per minute the app uses, how real Windows WASAPI behaves, or how real MP3/AAC mixes sound. Those require the Surface and a Windows test machine.

---

## 4. Architecture options compared

The ratings are a mix of measured facts (**[OBS]**, cloud only) and engineering judgement (**[ASSUME]**). No rewrite option has been built or benchmarked on the Surface.

| Option | Stack | GPL-3.0-only fit | Memory on 8 GB | Idle CPU, heat, battery | Startup | UI responsiveness | Effort / risk | Verdict |
|---|---|---|---|---|---|---|---|---|
| **A. Incremental Python/PyQt5 + FFmpeg** | Keep current stack; refactor graph, paths, UI | PyQt5 is GPLv3/commercial; FFmpeg build needs licence review | Good today: 81–158 MB measured **[OBS]** | Idle 0% measured; edit and stretch restart FFmpeg graph; later graph starts can exceed queue **[OBS]** | 0.46 s cloud **[OBS]** | Paint 4.5–8.5 ms cloud; stylesheet hitch; inspector overflow **[OBS]** | Lowest rewrite risk; Windows still needs Python/FFmpeg packaging; ceiling limited by subprocess engine | **Baseline only**; not the target |
| **B. Rust core + Qt 6 Widgets UI** | Rust `cdylib`/static library + C ABI; Qt 6 Widgets/C++20 shell | Qt 6 LGPLv3 or GPLv3; Rust crates permissive/MPL; Signalsmith MIT. Legal review required | Low expected: bounded per-clip PCM, no Python runtime or WebView **[ASSUME]** | Persistent audio thread; idle sleeps on a command/event queue; workers capped; best expected perf/W **[ASSUME]** | Low expected; Qt + Rust app startup not measured here | Native widgets and cached CPU painting; Qt 6 improves HiDPI/accessibility; UI never blocks on audio **[ASSUME]** | High: new codebase, FFI boundary, Qt 6 deployment, migration; two languages | **Recommended** |
| **C. C++20 core + Qt 6 Widgets** | One C++ codebase, Qt 6; optional Signalsmith Stretch | Fits if Qt 6 + MIT/permissive libraries; JUCE/Tracktion not compatible as-is | Low, similar to B; fewer runtime layers, more manual lifetime work **[ASSUME]** | Same persistent-engine benefits as B **[ASSUME]** | Low expected, unmeasured | Strong; single language simplifies UI/core calls | High; memory-safety and dependency/build burden; more code per feature | **Second choice** if the team prefers one language |
| **D. Tauri 2: Rust core + web UI** | Rust backend, HTML/JS frontend in WebView2 (Windows) / WebKitGTK (Linux) | Tauri Apache-2.0; web stack can fit | Higher expected: webview processes, JS heap and browser caches sit beside audio buffers **[ASSUME]** | Webview compositing and timers can add idle work; WebKitGTK version varies by distro **[DOC]** | Variable; webview init adds work **[ASSUME]** | Good for forms; canvas timeline needs care; accessibility depends on webview | Medium-high; HTML UI easy, native audio/desktop integration still new | **Not recommended for a fanless target**; revisit only for a web-first product |
| **E. Pure Rust UI (Slint / iced / egui)** | Rust core + Rust UI, one binary | Slint offers GPL-3.0-only; iced MIT; egui MIT/Apache **[DOC]** | Lowest expected runtime overhead **[ASSUME]** | egui's immediate mode can redraw continuously unless carefully gated; Slint/iced retain state **[ASSUME]** | Low expected, unmeasured | Custom widgets good; table/tree, IME, accessibility and touch parity less mature than Qt **[ASSUME]** | Medium-high; more custom widget work; fewer ready desktop conventions | **Fallback** if Qt 6 deployment or licensing becomes a problem |

### Why option B

1. **It removes the measured bottleneck.** The 0.62–0.83 s stretched-graph startup and the 0.20 s 8-track restart disappear as an edit mechanism. A persistent mixer handles ordinary edits in one audio block plus a ramp. **[ASSUME, based on OBS timings]**
2. **It fits the power budget.** The audio thread sleeps when stopped, analysis workers are capped, and the UI does not pay Python interpreter/GIL costs or WebView compositing costs. The best way to keep a fanless tablet cool is to do less work per edit and per frame. **[ASSUME]**
3. **Qt 6 Widgets is the safer UI bet on Windows and Linux.** It provides native-feeling tables, dialogs, keyboard navigation and accessibility. Qt 6 is supported on Windows 10/11 and modern Linux distributions. **[DOC]** The current waveform is already custom-painted; that logic can be ported behind the same cached-tile idea.
4. **Licensing can stay coherent.** Qt 6's LGPLv3/GPLv3 and the app's GPL-3.0-only are compatible in principle; LGPL obligations for Qt must be met (dynamic linking or relinkable objects, notices, source for Qt changes). Avoid JUCE (AGPLv3 or commercial) and Tracktion (GPLv3 or commercial) unless Eandab0t changes the licence strategy. **[DOC/ASSUME — get legal review before release.]**
5. **C++ stays where it is strongest.** Signalsmith Stretch is a header-only C++11 MIT library that can be wrapped behind the same C ABI and benchmarked against the current Rubber Band quality. Rubber Band is GPL-2.0-or-later and is a legal fallback under GPL-3.0-only, but its commercial dual licence adds complexity. **[DOC]**

### Why not an all-C++ or pure-Rust UI first

- **All-C++** is a reasonable second choice and removes FFI. It is not recommended first because memory ownership across decoder caches, resamplers and lock-free audio buffers is harder to keep safe, and the Rust ecosystem covers the needed primitives well. If the owner strongly prefers one language, choose C++ + Qt 6 and keep the same architecture and gates.
- **Pure Rust UI** removes Qt from the bundle, but the team would rebuild table, focus, IME, accessibility and touch conventions. egui's immediate-mode loop also needs strict redraw control to protect idle power. Prototype it only if Qt deployment is rejected.
- **Tauri/Electron-style web UI** is excluded from the recommended path because the webview adds memory and compositing work that a fanless 8 GB tablet does not need for a waveform editor. **[ASSUME]**

---

## 5. Proposed architecture

### 5.1 Components and boundary

```text
+-----------------------------------------------------------+
| Qt 6 Widgets UI (C++20)                                   |
|  Studio · Library · Hubs · dialogs · cached waveform view |
+-----------------------------+-----------------------------+
                              |  versioned C ABI
                              |  commands ↓      snapshots/events ↑
+-----------------------------v-----------------------------+
| fusion-core (Rust library)                                |
|  Project + migration   Library index + manifest cache     |
|  Decode workers        Analysis workers (FFT/BPM/key)     |
|  Realtime AudioEngine  Export worker                     |
|  Extension host bridge (isolated)                         |
+-----------------------------+-----------------------------+
                              |
        +---------------------+----------------------+
        |                     |                      |
  cpal output          encoder/helper       optional tool
  WASAPI / ALSA        (MP3, unsupported)   processes (stems,
  (PipeWire via ALSA)                       downloader)
```

- The **UI owns no audio state** that the audio thread reads. It sends commands ("set master −3 dB", "move clip", "play from 12.0 s") and renders snapshots/events from the core.
- The **core never calls Qt**. Its public surface is a small C ABI with opaque handles, integer error codes, POD structs and UTF-8 strings; UI callbacks arrive through a thread-safe event queue. This keeps the boundary testable and leaves room for another UI later.
- **One writer of project state.** Edits run on a core command thread, are validated, appended to undo history and published as a new immutable schedule. The UI receives the new snapshot after validation.

### 5.2 Persistent real-time audio engine

**Audio thread rules [ASSUME]:**

- No heap allocation, file I/O, locks, logging, Python, Qt or extension calls in the callback.
- Read one immutable `Schedule` snapshot. Each active clip has a `ClipPlan`: source handle, source offset, length, speed, pitch, gain envelope, fades, effect settings and pre-decoded/stretched PCM ring.
- Decode and stretch workers fill ring buffers ahead of the playhead. A 1 s stereo float32 prebuffer at 44.1 kHz costs about 0.35 MB per active clip; 2 s costs about 0.7 MB. Even eight 2 s prebuffers are about 5.6 MB, well within 8 GB.
- **Gain, master level, pan and effect parameters** are smoothed targets in the callback. A slider drag changes a target; it does not rebuild a graph.
- **Structural edits** (move, trim, split, replace, change speed/FX) create a new schedule generation. The audio thread continues the old generation and crossfades to the new one over 5–20 ms at the next block boundary when ready.
- **Seek** requests a new generation at the target position. Old audio fades out; new audio starts after prebuffer. The UI shows "Preparing…" if the worker cannot meet the next buffer, rather than blocking.
- **Output:** `cpal` enumerates WASAPI (Windows) and ALSA (Linux; PipeWire/Pulse through their ALSA compatibility where present). Request the device's preferred rate and resample from the project rate, or resample the device stream. Offer 44.1/48 kHz and a buffer-size choice; default to 512–1024 frames plus the safety queue. **[ASSUME — verify on hardware.]**

**Consequence for the edit bug:** the old app measured 622–830 ms to restart a stretched graph. The new path has no graph to start; while a worker prepares a stretch change, the old clip keeps playing. Gate: edit-to-audio p95 ≤100 ms on the Surface with 8 active tracks, and zero dropouts in a 60-minute battery session. **[ASSUME — not yet measured.]**

### 5.3 Decode, analysis, stretch and export

| Job | Proposed implementation | Notes |
|---|---|---|
| Decode | [Symphonia](https://github.com/pdeljanov/Symphonia) (pure Rust, MPL-2.0) for MP3, AAC/M4A, FLAC, WAV, OGG/Vorbis, AIFF, ALAC; verify each format on real files | Avoid an external process for every clip. MPL-2.0 is file-level copyleft; keep licence notices and do not modify MPL files without publishing those changes. |
| Fallback decode | Bundled helper process for formats Symphonia does not cover (for example Opus or video containers) | Must resolve from the app bundle, never `/usr/bin`; failure is a clear "unsupported format" row, not a crash. |
| Analysis | Rust port of the current 100 Hz onset envelope, autocorrelation tempo, chroma/key templates and peak extraction, using `realfft`; workers capped | Preserve the current algorithm first; improve accuracy only with licensed annotated recordings. Cache analysis by source hash + algorithm version. |
| Time stretch / pitch | [Signalsmith Stretch](https://github.com/Signalsmith-Audio/signalsmith-stretch) (C++11, MIT) behind a C ABI; benchmark against Rubber Band before choosing | Signalsmith says stretch sounds best for modest ratios (about 0.75–1.5×), which matches the Automix range. Quality on vocals/drums must be listened to, not assumed. Rubber Band library (GPL-2.0-or-later) remains a legal fallback. |
| Realtime mix | Rust PCM mixer; same DSP blocks used by export | No second render pipeline. Preview may lower stretch quality/resampling under a preview setting; export always uses final quality. |
| Export | Offline worker renders PCM with the same clip/effect code, then encodes WAV/FLAC natively; MP3 via bundled LAME/FFmpeg helper | Export must be deterministic for the same input/version, cancellable, and never overwrite silently. Level check (integrated LUFS/true peak) can reuse an EBU R128 implementation or the verified helper. |
| Audio output | [`cpal`](https://github.com/RustAudio/cpal) — WASAPI on Windows, ALSA on Linux (Apache-2.0) | Test shared/exclusive modes, device unplug, Bluetooth sample-rate changes and suspend/resume on real machines. |
| Stems / downloader | Optional tool processes with explicit setup and their own folder; no default install | Demucs/ONNX model size and CPU cost stay outside the core beta. Keep cache naming from day one if stems are enabled. |

### 5.4 UI layer

- **Qt 6 Widgets**, not QML in the first beta. The app is table-, form- and custom-canvas-heavy; Widgets gives native focus, menus, dialogs and accessibility with less runtime overhead than a QML scene graph. **[ASSUME]**
- **Model/view separation:** library, clips, markers and undo are core models; the Qt model is a thin adapter. A project load never rebuilds audio objects on the UI thread.
- **Timeline painting:** cached waveform tiles keyed by media hash, analysis version, device pixel ratio and colour; paint only damaged rectangles; one playhead overlay update per display tick; no full stylesheet reapply for ordinary state changes. The current 8.5 ms median for 200 clips is a useful baseline; the target is p95 ≤12 ms on this class of cloud VM and ≤14 ms on the Surface at 1280 × 720, 200 clips. **[ASSUME]**
- **Frame pacing:** 60 Hz target while interacting/playing; 30 Hz in Battery saver. Stop timers entirely when idle. Never animate for decoration.
- **Dialogs:** native file dialogs; one clear primary action; progress and cancel for every long job; no modal "Addons" mixed with the media queue.

### 5.5 Thread and power policy

| Mode | Audio | Decode/prebuffer | Analysis | Export | UI tick |
|---|---|---|---|---|---|
| Idle / stopped | Sleeping | On demand | On demand | Off | Event-driven, no timer |
| Playback, Balanced | Audio thread + safety queue | 1–2 workers | Background, 2 workers; yield to playback if dropouts appear | Off | 60 Hz max |
| Playback, Battery saver | Same | 1 worker | 1 worker, paused while playing unless user starts it | Off | 30 Hz max |
| Analysis/import only | Idle | 1–2 workers | 2 workers default, 1 in Battery saver | Off | Progress only |
| Export | Stopped or allowed if user chooses | 1 worker | Paused | Up to `cores − 1` workers, user-visible load and cancel | Progress only |

These policies are design commitments, not claims of measured energy savings. The actual test is battery drain over the same 60-minute project on the Surface, with screen brightness and background apps fixed.

### 5.6 Provisional release gates

These are targets to prove in the prototype. They are **not current results**.

| Gate | Target | Where measured |
|---|---|---|
| Cold start → usable window | ≤2.0 s | Surface, battery and AC, 10 runs |
| Warm start → usable window | ≤1.0 s | Surface, 10 runs |
| Idle working set | ≤150 MB | Surface, 5 min after launch, no jobs |
| Two active tracks, playback working set | ≤300 MB | Surface, 10 min |
| Playback CPU, two unity tracks | ≤5% of one core average | Surface, battery, 10 min; read process CPU, not only UI load |
| Edit-to-audio latency, 8 active tracks, p95 | ≤100 ms, including a tempo/pitch change | Surface, on-device event trace aligned with audio output |
| Audio dropouts | 0 underruns in a 60 min battery session | Surface, WASAPI shared mode, built-in output and headphones |
| Timeline full repaint, 200 clips | Median ≤8.5 ms, p95 ≤12 ms (cloud); p95 ≤14 ms on Surface | Offscreen paint probe and Surface diagnostics |
| Migration corpus | 100% semantic round-trip, zero source edits | CI test fixtures from the current app |
| Energy | Report battery %/h and available power/energy counters for old vs new on the same session | Surface only; no prediction from cloud |

---

## 6. File migration

### 6.1 Rules

1. **Old files are never rewritten on open.** Open a v1/v2 `.fusion` read-only, migrate in memory, and show the project normally.
2. **First save makes a backup by copy, not hard link.** Write `<name>.fusion.v1-backup` or `.v2-backup`; verify the backup by hash/size; abort the save if the backup fails. This fixes #32 on exFAT, FAT, network shares and sandboxes. Save As leaves the old file untouched.
3. **Save is atomic everywhere.** Write a temporary file in the destination folder, flush and fsync, then rename over the old file. No hard-link or POSIX-only operation is required on the save path.
4. **Missing media does not fail the load.** A project opens with unavailable rows and clips; playback skips or mutes them with a clear message, and **Relink missing** is always reachable.
5. **Media identity is content + display metadata.** Clips reference `media_id` (source SHA-256 plus size) and carry a fallback path and original filename. A path is a locator, not the identity.
6. **Old builds are not expected to open v3.** The backup is the rollback path: copy `<name>.fusion.v2-backup` to a `.fusion` name and open it in Alpha 8.

### 6.2 Migration flow

```text
open .fusion
  └─ read header/version, size cap, JSON validation
       ├─ version 3 → load directly
       ├─ version 1/2 → parse with current-app field manifest
       │     ├─ normalise clips, lanes, envelopes, Sample Mode, FX, patterns, unknown fields
       │     ├─ resolve each source:
       │     │    1. recorded absolute path (handle / and \)
       │     │    2. project-relative / portable-media path (reject traversal)
       │     │    3. project folder + original filename
       │     │    4. library index by content hash + filename
       │     │    5. unavailable row → Relink missing
       │     └─ build in-memory v3 model; never modify the file
       └─ first explicit save
             ├─ create verified .vN-backup by copy
             ├─ write temp v3 JSON, fsync, atomic rename
             └─ keep backup until the user deletes it
```

### 6.3 Schema v3 outline

```json
{
  "format": "fusion-project",
  "version": 3,
  "project": {"id": "…", "bpm": 120, "backing_clip": "…", "master_db": -3},
  "media": [{
    "id": "sha256:…",
    "original_filename": "Blue-Hour-Breaks.mp3",
    "tag_title": "Embedded title, if any",
    "display_name": "Blue-Hour-Breaks",
    "path": "/music/Blue-Hour-Breaks.mp3",
    "portable_path": null,
    "duration_s": 184.2
  }],
  "lanes": [{"id": 0, "name": "Lane 1", "gain_db": 0, "mute": false, "solo": false, "color": null}],
  "clips": [{
    "id": "…", "media_id": "sha256:…", "lane": 0, "start_s": 0.0,
    "source_start_s": 0.0, "length_s": 184.2, "speed": 1.0, "pitch_st": 0.0,
    "gain_points": [], "tone_points": [], "fx": [], "fade_in_s": 0.0, "fade_out_s": 0.0
  }],
  "extensions": {"vendor.extension-id": {}},
  "legacy": {"source_version": 2, "unmapped": {}}
}
```

`legacy.unmapped` keeps fields the v3 reader does not understand, so a save does not silently drop extension data. The exact field coverage must be generated from the Alpha 8 reader and tested, not typed from this outline.

### 6.4 Bug-specific acceptance cases

- **#32:** saving a migrated v1 project when `link(2)` is unavailable or denied succeeds and leaves a verified backup.
- **#33:** relink accepts a replacement whose duration covers `source_start + min(source segment, sample length)`, not the repeated timeline length. A looped 1 s sample extended to 8 s accepts a 2 s replacement.
- **#34:** relinking to the original path keeps exactly one library entry and the saved project reloads.
- **#35:** New/Open clears or validates the clipboard; Paste never creates a clip without a media row.
- **#8/#43:** filename is the primary label; tag title is secondary. Cached stems keep `<original name> – Vocals` in metadata and are distinguishable across songs.
- **Unknown fields:** save/reload keeps them; opening a future version shows a clear "made by a newer version" message and does not overwrite it.

### 6.5 Migration test corpus

Build fixtures from the current app before removing its writer:

- v1 and v2 blank projects; projects with 16 lanes, split clips, reversed clips, trim, duplicate, repeated Sample Mode clips, phase offsets, gain and tone keyframes, Hold mode, declick/mix fades, clip/lane colours, Beat Lab patterns, Smart Sync-derived clip values, portable media and unknown extra keys.
- Missing source, moved source, symlink, read-only source folder, non-hard-link filesystem, path with spaces/Unicode, very long path, same-path relink, cross-OS separator conversion.
- Projects with 450+ clips and long timelines; a corrupt project and a future-version project.

Every fixture asserts semantic equality after migration (clip timing, envelopes, source segment, display names), source files unchanged, reload stability, and rollback to the backup.

---

## 7. Cache layout

### 7.1 Directories

```text
Linux cache (disposable):  ${XDG_CACHE_HOME:-~/.cache}/fusion-studio/
Windows cache:             %LOCALAPPDATA%\FusionStudio\cache\

  analysis/<source_sha256>/analysis-v5.json
  waveform/<source_sha256>/<analysis_version>/<dpr>/<colour>/<tile>.bin
  stems/<source_sha256>/<model_id>/<quality>/manifest.json
      vocals.wav  drums.wav  bass.wav  other.wav  instrumental.wav
  render-temp/…

Linux user data (kept):    ${XDG_DATA_HOME:-~/.local/share}/fusion-studio/
Windows user data:         %APPDATA%\FusionStudio\
  extensions/<extension_id>/
  recovery/
  presets/
  library-index/
```

The cache is disposable; user data is not. A fresh profile has no analysis, no stems and **no extensions**. Projects stay wherever the user saves them.

### 7.2 Keeping the original filename

The cache key stays the content hash, so identical files still share work and a moved file still gets a hit. Names are **metadata**, never path keys:

```json
{
  "schema": 1,
  "source_sha256": "…",
  "original_filename": "My Song.mp3",
  "display_name": "My Song",
  "tag_title": "Embedded tag title, if different",
  "artist": "…",
  "source_path_at_import": "D:\\Music\\My Song.mp3",
  "source_path_latest": "E:\\Set\\My Song.mp3",
  "analysis_version": 5,
  "created_at": "…",
  "last_used": "…",
  "outputs": {
    "vocals.wav": {"display_name": "My Song - Vocals.wav"},
    "instrumental.wav": {"display_name": "My Song - Instrumental.wav"}
  }
}
```

Behaviour:

- **Library and timeline show `display_name`; the original filename is always visible as secondary text or tooltip.** Embedded tags are shown as secondary metadata, never as a silent replacement for the filename.
- **A renamed or moved source keeps a cache hit by content hash.** Update `source_path_latest` and keep `original_filename`; do not copy the audio just to rename it.
- **Two songs with the same generic output name** still have different hash folders and different source names in their manifests, so their library rows are distinguishable.
- **Collisions do not overwrite:** any user-facing copy made outside the cache gets a numbered suffix; the cache path never changes.
- **Eviction** uses `last_used` and size within an explicit budget. Active projects, recovery data, pinned stems and user extensions are never evicted. The Settings → Storage screen owns the cache size; Performance shows current usage and links to it.
- **Stems have a separate budget/opt-in** because a four-stem result is much larger than analysis JSON. Removing stems frees space without touching sources or projects.

Cache writes are atomic: write a temporary sibling, fsync, rename. A corrupt or incomplete entry is treated as a miss, never as trusted data.

---

## 8. Extension system: empty on fresh install

### 8.1 Scope

- **Fresh install has zero extensions.** The Extensions hub shows an empty state: "No extensions installed", an **Open extensions folder** button, an **Extension author guide** link and a short warning about third-party code.
- **Included optional tools are not extensions.** Beat Lab, Smart Sync, Visualizer, stem separation, the media downloader and Prefabs are packaged tools with their own entries under **Tools**. They are off or idle until opened, and they do not appear as installed extensions. This keeps the extension list honest and avoids the current Add-ons/Settings overlap in #39.
- **No store, no auto-download, no bundled third-party packs** in beta. Users install by placing a folder in the extensions directory themselves; the app discovers it but does not run it until the user enables it.

### 8.2 Folder and manifest

Linux: `${XDG_DATA_HOME:-~/.local/share}/fusion-studio/extensions/<id>/`
Windows: `%APPDATA%\FusionStudio\extensions\<id>\`

```json
{
  "manifest_version": 1,
  "id": "com.example.set-notes",
  "name": "Set Notes",
  "version": "1.0.0",
  "api_version": "1",
  "min_app_version": "0.2.0",
  "description": "Shows cue notes in a side panel.",
  "author": "Example",
  "homepage": "https://example.invalid/set-notes",
  "entry": "extension.wasm",
  "permissions": ["view.side_panel", "project.read"]
}
```

- Discovery validates manifest schema, ID format, path containment, version compatibility and file limits **before** enabling. Symlinks/traversal are rejected.
- States: `disabled`, `loaded`, `error` with a readable message. A malformed or crashing extension never prevents Studio from opening or playing audio.

### 8.3 Lifecycle and isolation

```text
discover → validate → listed as disabled → user enables → show permissions
   → load in extension host → loaded view / command hooks
   → user disables or quits → unload view, cancel calls → disabled
   → crash / timeout / bad manifest → error state, core stays usable
```

- **Recommended beta runtime:** logic in a sandboxed WASM component (or a separate host process) with host functions exposed only for granted permissions. No direct filesystem, network or audio-callback access. A view extension draws through a small declarative UI API, not arbitrary native widgets.
- **If Eandab0t chooses trusted in-process code instead:** treat every extension as fully trusted local software with a clear warning, load views out of the audio thread, catch errors at the boundary, and still unload cleanly. This is faster to build and matches the current #42 direction, but it is weaker isolation. The decision is listed in the summary.
- **Hooks for v1:** one side-panel view (`view.side_panel`), user-invoked commands (`command.run`), read-only library/project metadata (`project.read`), and export/transform hooks that return data to the core (`export.transform`). No hook may mutate the realtime audio callback or write source audio.
- **API versioning:** `api_version` is additive within a major version; incompatible changes bump it. Extensions declare `min_app_version`. The author guide includes a minimal working example, manifest reference, permission table, packaging rules, failure behaviour and a test checklist.
- **Limits:** per-call memory/time quotas, no background execution after disabling, no automatic updates, no telemetry from extensions.

### 8.4 Deliverables for the extension contract

1. `docs/EXTENSIONS.md` in the new tree (and a link from README).
2. One example extension source in the repository, not installed by the package.
3. A host-side conformance test suite: valid manifest loads, disable unloads, malformed manifest shows an error, crash/timeout is contained, fresh profile lists zero extensions, no network access without permission.

---

## 9. Beta scope that can ship first

### 9.1 In scope for `0.2.0-beta.1` [ASSUME]

- **Platforms:** Windows 11 x64 (installer plus portable ZIP) and Linux x86-64 (Debian/Ubuntu `.deb`; AppImage if it passes clean-machine tests). CI builds both. Minimum OS and package format need Eandab0t's confirmation.
- **Import:** local files and folders; WAV, MP3, FLAC, AIFF, AAC/M4A, OGG/Vorbis after real-file validation; embedded metadata shown as secondary. No mandatory network.
- **Library:** filename-first search, sort, multi-select, add/preview, missing-file relink, original-name retention, simple crates/playlists only if they fit after the core gates.
- **Editor:** 16 lanes, drag, trim, split, duplicate, delete, undo/redo, recovery, clip/lane gain, fade in/out, gain keyframes (Linear/Hold), Sample Mode, 17 existing effect types where validated, transitions (equal-power), Set backing, Sync, manual BPM/first-beat/tap correction, Automix draft as an optional review step if ported.
- **Playback:** persistent engine, seek, preview, loop clip, live edit with short crossfade, device selection, Audio load/peak meter, Battery saver and Balanced profiles, no scrub by default.
- **Export:** WAV (16/24-bit), FLAC, MP3 via bundled helper; range/all; no overwrite; loudness/true-peak check; cancel; deterministic output.
- **Files:** migrate v1/v2 `.fusion`; schema v3; verified copy backups; cache with original filenames; no `/usr/bin` assumptions.
- **UI:** the 1280 × 720 layout, labels, icon/colour modes, Settings, Performance and Extensions hubs in [the UI plan](03-ui-polish-space-plan.md); keyboard access and readable focus/unchecked states.
- **Diagnostics:** first-PCM, underruns, edit-to-audio, paint and job timings; privacy-safe export. Surface measurements recorded in the release notes.

### 9.2 After beta.1, or behind Tools

- Stem separation and downloader (existing optional tools, rebuilt on the new helper system).
- Beat Lab (perform/edit split, pattern-block song timeline from #45).
- Smart Sync automatic proposals and variable-tempo warping.
- Visualizer and video export.
- Prefabs/free-CC catalog (#46), online extension discovery, marketplace.
- VST/AU, controller mapping, MIDI, cloud sync, accounts, collaboration.

### 9.3 Work order and gates

| Step | Deliverable | Gate to pass before the next step |
|---|---|---|
| **0. Freeze reference** | Migration fixtures and benchmark/video captures from Alpha 8; written beta scope; decision on stack/licence/extensions | Fixtures open and round-trip in Alpha 8; no existing local work is overwritten |
| **1. Engine spike** | Rust core + C ABI: decode, PCM mixer, cpal output, mutable schedule, live gain/clip edit, WAV/MP3 export | 8-track live edit with zero dropouts on Linux test host and Surface; edit-to-audio p95 ≤100 ms; RSS and CPU recorded |
| **2. Shell spike** | Qt 6 Widgets Studio at 1280 × 720 using real core snapshots; open/import/play/seek/export | One primary action; no inspector horizontal scroll; keyboard-only import→play→export test |
| **3. Migration** | v1/v2 reader, v3 writer, backup copy fallback, library/relink, cache manifest | Full corpus passes; corrupt/future files rejected safely; old source bytes untouched |
| **4. Beta editor** | Sync, grid correction, transitions, keyframes, Sample Mode, FX, undo, recovery, export checks | Parity matrix against Alpha 8, with known differences written down |
| **5. Windows and packages** | Windows installer/portable, Linux packages, CI, helper resolution, code-signing decision | Clean Win11 and Debian 13 install/run/uninstall; no absolute helper paths |
| **6. Extensions and hubs** | Extensions host, empty state, author guide, Settings/Performance/Extensions hubs | Fresh install has zero extensions; bad extension is contained; hubs fit 1280 × 720 |
| **7. Surface beta gate** | 60 min battery session, 8-track mix, real recordings, thermal/battery counters, listening pass | Zero underruns, startup/memory/latency targets met or explicitly waived in release notes |

No calendar estimates are given here; the gate results should drive the schedule.

---

## 10. Risks, unknowns and decisions

### Main risks

| Risk | Why it matters | Mitigation |
|---|---|---|
| Migration loses an edge case | Users trust the app with hours of work; #32–#35 already show four real failure modes | Fixture corpus from the current writer, semantic diff, backups, no in-place open writes, user testing |
| Native engine quality differs from current FFmpeg/Rubber Band | A rewrite can sound worse even if it starts faster | Keep current render as reference; null tests and listening tests on licensed material; choose stretch library by measurement |
| Surface performance is worse than cloud | 2-vCPU cloud VM is not a fanless Surface i5; thermal throttling can change everything | Gate 1 prototype on the Surface before porting features; keep Eco/worker caps; measure battery power and thermal counters |
| Qt 6 deployment and licensing overhead | LGPL obligations, plugin deployment, Windows runtime redistributables | Dynamic Qt linking, notices, CI smoke tests on clean VMs, legal review; pure-Rust UI only as fallback |
| Scope creep from Beat Lab/stems/visualizer | The whole current feature list would delay a reliable beta | Beta.1 is the core editor; optional tools ship after the audio/data gates |
| Extension host is over- or under-engineered | In-process code is risky; a full sandbox can consume the beta | Decide trust model now; ship the empty state, manifest, discovery and disable/error lifecycle first |

### Open questions for Eandab0t

1. Approve Rust core + Qt 6 Widgets as the prototype, or choose all-C++/pure-Rust?
2. Keep GPL-3.0-only and use Qt 6 under LGPLv3/GPLv3, or reconsider licensing for JUCE/Tracktion?
3. Are extensions **sandboxed** or **trusted local code**? Should bundled tools (Beat Lab, stems, visualizer) leave the Extensions hub entirely?
4. Which beta packages are required: Windows installer + portable, Linux `.deb`, AppImage? Is a Windows code-signing certificate available (a spending decision)?
5. Can the beta bundle an FFmpeg/LAME helper for MP3 and unsupported formats, or must the core handle MP3 with no helper process?
6. Is the Surface the only performance gate, or must a 4 GB machine and Windows 10 also pass?
7. Is the public name staying "FusionStudio" for beta, given the documented Blackmagic Fusion Studio collision?

### Sources for technical claims

- Surface: [Microsoft fact sheet](https://news.microsoft.com/wp-content/uploads/prod/sites/562/2019/10/Surface-Pro-7-fact-sheet-10-3.pdf), [PC Watch fanless report](https://pc.watch.impress.co.jp/docs/news/1210819.html), [Notebookcheck review](https://www.notebookcheck.net/Microsoft-Surface-Pro-7-Core-i5-Review-More-Like-a-Surface-Pro-6-5.442851.0.html).
- Qt: [Supported platforms](https://doc.qt.io/qt-6/supported-platforms.html), [Licensing](https://doc.qt.io/qt-6/licensing.html), [LGPL obligations](https://www.qt.io/development/open-source-lgpl-obligations).
- Rust audio: [cpal](https://github.com/RustAudio/cpal), [Symphonia](https://github.com/pdeljanov/Symphonia), [rubato](https://github.com/HEnquist/rubato), [realfft](https://github.com/HEnquist/realfft).
- Stretch: [Signalsmith Stretch](https://github.com/Signalsmith-Audio/signalsmith-stretch) and its [MIT licence](https://github.com/Signalsmith-Audio/signalsmith-stretch/blob/main/LICENSE.txt); [Rubber Band licensing](https://breakfastquay.com/rubberband/license.html).
- Alternatives: [Tauri](https://github.com/tauri-apps/tauri), [Tauri webview versions](https://v2.tauri.app/reference/webview-versions), [Tauri process model](https://v2.tauri.app/concept/process-model), [Slint](https://github.com/slint-ui/slint), [iced](https://github.com/iced-rs/iced), [egui](https://github.com/emilk/egui).
- Licence constraints: [PyQt5 licensing](https://www.riverbankcomputing.com/static/Docs/PyQt5/introduction.html), [JUCE licence](https://github.com/juce-framework/JUCE/blob/master/LICENSE.md), [Tracktion Engine FAQ](https://engine.tracktion.com/), [FFmpeg legal](https://ffmpeg.org/legal.html).
- Existing repo evidence: [upgrade audit](../UPGRADE.md), [Alpha 8 notes](../ALPHA8.md), [native performance](../NATIVE_PERFORMANCE.md), [reliability notes](../RELIABILITY.md).
