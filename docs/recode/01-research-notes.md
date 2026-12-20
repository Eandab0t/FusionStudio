# FusionStudio beta research notes

**Status:** draft for discussion, 20 December 2026. **Baseline:** `main` at `4b45db6` (Alpha 8 candidate). No application code, project data or local issue branch was changed in this pass.

## Next step and decisions (short)

**Do next**
- Treat data safety and file migration as beta blockers before adding features: fix issues **#32–#35**, then add the existing-project migration tests to the release gate.
- Replace the "rebuild the FFmpeg filter graph after every edit" preview path with a persistent audio engine. The new measurements show that graph startup alone is **0.20 s for 8 tracks** and **0.62–0.83 s when time stretching**, while the preview queue holds only **250 ms**.
- Keep the current app as the migration baseline. Port the already-agreed UI direction from **#29, #37, #39, #41 and #42** into the recode instead of continuing to polish the PyQt5 layout.

**Needs Eandab0t's decision**
- Is the first beta the **core editor only** on Windows and Linux, with Beat Lab, stems, visualizer and Prefabs moved out of the beta gate?
- Which extension trust model should beta use: trusted local code, or a sandboxed extension host?
- Is the public product name settled? The [existing research](https://github.com/Eandab0t/FusionStudio/blob/main/docs/RESEARCH.md) records a naming collision with Blackmagic Design's Fusion Studio.

**Evidence labels used below**
- **[OBS]** Observed in this repository, its open issues, or measured on the Linux cloud test machine on 20 December 2026.
- **[DOC]** Stated by an official manual, help page or licence page. A documented feature is not an independent quality or performance benchmark.
- **[ASSUME]** A recommendation or inference for the Surface Pro 7, Windows, real music or beta users. It is not yet verified.

---

## 1. Scope and method

This note covers what a casual DJ needs in a beta, what established DJ and audio editors do well, and what is currently wrong or fragile in FusionStudio. It is based on:

- `README.md`, `STATUS.md`, `ROADMAP.md`, `docs/RESEARCH.md`, `docs/UPGRADE.md`, `docs/ALPHA8.md`, `docs/FRONTEND_V2.md`, `docs/RELIABILITY.md` and the current source layout.
- The public issue set on 20 December 2026: **41 open issues**. Issue **#5 is closed**; **#6 and #7 repeat the same checkbox and failure-reporting problems** and are still open. Issues **#32–#46** are all open.
- Official product help and manuals for the products named below. No proprietary binary was inspected, and no hands-on test of a commercial DJ product was done in this pass.
- New runtime measurements on this Linux cloud VM. Environment, methods and numbers are in [the recode draft](02-recode-draft.md#3-measured-baseline-linux-cloud-vm). These are **cloud numbers, not Surface numbers**.

---

## 2. What a casual DJ needs in a beta

| Need | What the evidence says | What beta should do |
|---|---|---|
| Get music in without reading a manual | Serato documents dragging files or folders into the library. Mixxx documents importing a library and then pressing Analyze. **[DOC]** | Make **Import audio** and drag-and-drop obvious. Show progress and plain-language errors. Never dead-end on one bad file. |
| Trust the beat grid, or fix it quickly | Mixxx says Sync needs an accurate BPM and beat grid; Serato says the same and documents manual grid editing. **[DOC]** | Show BPM, first beat and a confidence/check cue. Offer tap BPM, use cursor and one-click snap. Do not hide the fact that a grid is an estimate. **[ASSUME]** |
| Understand what Sync and the backing track will change | Mixxx documents Sync Lock and leader/follower behaviour. Serato documents simple and smart Sync. **[DOC]** | Keep one explicit **Backing track**. Show what Sync will change before applying it. Make Undo cover the whole change. **[ASSUME]** |
| Audition before committing | Mixxx documents a preview deck; Traktor documents browser preview; Audacity and Ableton document scrubbing/seeking. **[DOC]** | Keep library preview separate from timeline playback. Make "preview" and "export" clearly different actions. Scrub audio is optional, not the default. |
| Recover from moved or missing files | FusionStudio already has **Relink missing**, but #33 and #34 show two broken cases. **[OBS]** | Make missing media a recoverable state, not a load failure. Resolve by the original name and content hash, and never reject an entire project because one file moved. |
| Organise a short set | Serato and Mixxx document crates/playlists; rekordbox documents collection and export workflows; DJ.Studio exports M3U/M3U8/TXT/CSV tracklists. **[DOC]** | For beta, search, sort and multi-select are enough. Add playlist/tracklist export next. Smart crates and streaming-library import are later. **[ASSUME]** |
| Export with no surprises | DJ.Studio lists WAV/FLAC/MP3 export and explicit export scopes; Ableton exposes audio-processing load rather than just Task Manager CPU. **[DOC]** | Offer WAV/FLAC/MP3, a clear range choice, no-overwrite behaviour and a loudness/true-peak check. Show audio load so a low-power user can see trouble coming. |
| Run on a fanless tablet without fiddling | Microsoft rates the Surface Pro 7 i5 as a quad-core 10th-gen Core i5 with 8 GB option, 2736 × 1824 touch display; PC Watch reports the i3/i5 models are fanless. **[DOC]** | Ship one sensible low-power default, one visible Battery saver mode, capped background analysis, no mandatory network, and no account. Measure energy on the Surface, not on a cloud VM. |
| Know what is legal and what is optional | DJ.Studio requires 8 GB RAM and offers offline use after authorisation; FusionStudio ships no copyrighted recordings. **[DOC]/[OBS]** | Keep bundled audio out of the installer. Keep the downloader and stem models opt-in. Explain licence and network needs before the user relies on them. |

**Beta user in one sentence [ASSUME]:** someone with 10–40 local tracks who wants one good 20–60 minute mix, will correct a beat grid by ear, expects Undo to work, and will blame the app if a project loses a file or a transition drifts.

---

## 3. What real DJ and audio editors do well

| Product | Documented strength | Copy this | Avoid this for FusionStudio |
|---|---|---|---|
| **Mixxx** | Automatically analyses tracks for BPM, key, ReplayGain and waveform overviews; has a preview deck, several deck densities and keyboard control. Its manual says Sync needs a correct grid. **[DOC]** | Analysis in advance, separate preview, explicit sync state, compact layouts, keyboard access. | Live-deck and controller-first complexity; FusionStudio is an arrangement editor, not a four-deck performance app. **[ASSUME]** |
| **Serato DJ Lite/Pro** | Direct file/folder import, analysis on import, editable beat grids, crates, search-as-you-type and documented keyboard shortcuts. **[DOC]** | Low-friction import, a single search box, a clear selected-row state, and grid correction close to the waveform. | Hardware and licence checks in the main workflow. |
| **rekordbox** | Manual documents collection preparation, beat grid/quantise and an explicit EXPORT mode for DJ devices. **[DOC]** | Treat preparation as a first-class workflow and make the output step explicit. | Device/USB ecosystem assumptions. |
| **Traktor Pro** | Manual documents selectable layouts, including a preparation-oriented browser, and automatic/manual beat-grid correction. **[DOC]** | Purpose-built layouts instead of one crowded screen; preview without loading a deck. | Dense professional controls on first run. **[ASSUME]** |
| **VirtualDJ** | Reads playlists/crates from several DJ applications and marks some imported lists as not editable. **[DOC]** | Import/export interoperability with plain formats such as M3U, TXT and CSV. | Unclear read-only versus editable list states. **[ASSUME]** |
| **DJ.Studio** | Timeline-based mix preparation; transition editor; stem separation; export to audio, video, playlists and rekordbox; Windows/macOS with 8 GB minimum RAM. **[DOC]** | Guided "backing → sync → transition → export" path, reviewable draft order, broad playlist export. | Feature breadth that raises minimum hardware; stems/video should stay optional on an 8 GB fanless tablet. **[ASSUME]** |
| **Ableton Live** | CPU meter shows how close audio processing is to its deadline, not Task Manager CPU; docs explain that larger buffers reduce CPU load but add latency. **[DOC]** | A visible **Audio load** readout and buffer guidance written in plain words. | DAW depth, plug-in hosting and 16 GB comfort zone. **[ASSUME]** |
| **Audacity** | Documents scrubbing/seeking, playback shortcuts and exporting a project, selection or loop region. **[DOC]** | Explicit export scope and a scrub feature that is optional. | A long effects/menu surface that is not organised around beat matching. |

**Synthesis [ASSUME]:** the successful pattern is not "more controls". It is **a short path to a trustworthy grid, protected backing, reversible edits and a clear export**. FusionStudio already has most of those pieces; the beta problem is reliability, discoverability and low-power interaction cost.

---

## 4. Known FusionStudio problems

The table records the public issue text on 20 December 2026 and the code paths named there. Severity is a beta recommendation, not a label already on the issues.

| Issue | Area | What fails now | Beta severity / implication |
|---|---|---|---|
| **#5** (closed) | UI, diagnostics | Checkbox/radio indicator matched the canvas; failed jobs had no report path. The issue says a draft fix was opened as PR #5 but not merged. | **P0**: confirm the fix is actually in the beta tree; #6 and #7 still describe the same failures. |
| **#6** | UI accessibility | Unchecked checkbox/radio indicators have too little contrast, especially on inspector panels. | **P0**: form controls must be readable; add an offscreen visual assertion, not only a style edit. |
| **#7** | Diagnostics | Failed non-self-serve media jobs offer only Retry, Extensions, Copy and Save; no way to attach diagnostics to a report. | **P1**: add **Report problem** with sanitised diagnostics; do not send anything automatically. |
| **#8** | Library identity | Library row shows the embedded tag title instead of the filename, with no sign that they differ. A file named `Blue-Hour-Breaks.mp3` showed an unrelated tag title. | **P0** for trust: show filename first, tag as secondary/tooltip; keep both in the cache manifest. |
| **#32** | Migration | Saving a migrated v1 project calls `os.link()` without a fallback; exFAT/FAT/network/sandbox filesystems fail with `EOPNOTSUPP`/`EPERM`. | **P0**: never lose or strand an old project because a filesystem lacks hard links. Use copy fallback and verify the backup. |
| **#33** | Relink | Relink checks the timeline `length` instead of the Sample Mode source segment; a valid 2 s replacement for an 8 s loop of a 1 s sample is rejected. | **P0**: a recovered project must accept a valid replacement. Test looped Sample Mode explicitly. |
| **#34** | Relink | Relinking to the restored original path removes that path from `d["files"]`; save then load fails with `Bad clip`. | **P0**: same-path relink must keep one library entry and reload cleanly. |
| **#35** | Clipboard/project state | Copy → New/Open → Paste keeps the old clipboard; pasted clips have no library row or loaded media and cannot be repaired from the UI. | **P0**: clear or validate clipboard on project change; save/load validation catches the bad state too late. |
| **#36** | Build/test portability | `scripts/check.sh`, `tests/baseline.sh` and `scripts/build.sh` hardcode `/usr/bin/python3`; the isolated `HOME` hides user-site packages. | **P0** for contributor/CI sanity: honour a selected interpreter and keep its packages importable. |
| **#37** | Layout | Inspector content minimum is 267 px against a 258 px viewport at both 1280×720 and 1366×768; even an empty inspector shows a horizontal scrollbar. | **P0**: fix at the source (row widths or inspector width). The plan uses a 300 px inspector. |
| **#38** | Test reliability | `tests/desktop.py` waits a fixed 500 ms; on the review VM first PCM arrived at 0.6–0.7 s, so the test fails. | **P0** for release confidence: poll with a deadline; do not hide slower startup behind a longer sleep. |
| **#39** | Information architecture | Settings, Performance and Add-ons overlap: Performance is inside Settings, while Addons mixes extension switches, downloader install, worker count and the queue. | **P0** UI structure: separate **Settings**, **Performance** and **Extensions** hubs; keep old preference keys. The detail is in the UI plan. |
| **#40** | Low-power preview | Profiles change UI timer and media worker count only. There is no preview quality setting and no scrub preference (`scrub` has no code references). | **P1**: add preview-only Low/Balanced/High and an optional, off-by-default scrub. Export quality must not change. |
| **#41** | Action clarity | Most Inspector and Beat Lab buttons are undifferentiated text buttons; no option for icons or colour-coded groups. | **P1**: default to **Icons + text**; offer Text only and Colour tags as appearance options. Colour must never be the only meaning. |
| **#42** | Extensions | Fresh profile has zero extensions enabled, but there is no user extensions folder, load/unload lifecycle or author guide; built-ins are hardcoded in `Studio.__init__`. | **P0** for the extension contract: empty on fresh install, explicit enable, readable error state, documented manifest. |
| **#43** | Stem cache naming | Stems are stored and returned under hash paths; library rows become generic `vocals`, `drums`, etc. Two songs are indistinguishable; renaming the source loses its name in the UI. | **P1** for assets: keep content-hash reuse, store the original filename in a manifest and show `<Song> – Vocals`. |
| **#44** | Snapping | Snap defaults to Free and there is no command to snap already-selected clips; users must change the dropdown and drag back. | **P1**: add **Snap selected to beat/bar**, visible snap state and a drag guide. |
| **#45** | Beat Lab | Arrangement flattens takes into one 16-bar grid; no linked pattern blocks, free loop regions or resize handles; pads hide the selected pad/role on the timeline and take fixed space. | **P2** for core beta: keep Test/Jam; finish after the main editor and #17. |
| **#46** | Prefabs | Local imports work, but there is no reviewed free/CC pack catalog. | **P2**: link-out catalog only; licence text and source URL; never bundle audio or scrape sites. |

### Related defects outside that number range [OBS]

- **#24** records hardcoded `/usr/bin` tools in the media pipeline. `acquisition.py` names `/usr/bin/python3` (lines 133 and 458) and `/usr/bin/ffprobe` (line 254); `manager.py` reads `/usr/bin/ffmpeg`, `/usr/bin/ffprobe` and `/usr/bin/ffplay` (lines 354–358). `engine.py` already resolves `ffmpeg`/`ffprobe` from `PATH`, so the app is inconsistent about executable discovery.
- `scripts/build.sh` builds only an amd64 `.deb` with a launcher pinned to `/usr/bin/python3`; `packaging/` has no Windows installer and `.github/workflows/` has only `linux.yml`. **Windows is not a supported build today**, despite being a recode requirement.
- The current known limits in `STATUS.md` and `docs/UPGRADE.md` still matter for a beta: one constant tempo grid per clip, no verified variable-tempo maps or downbeat detection, reverse processing can need large memory, playhead position is based on submitted audio rather than device feedback, loop restart is not gapless, and the recommended width is 1366 px or more.

---

## 5. Engine and portability audit

### 5.1 The edit path rebuilds the audio graph

**What the code does [OBS]:** `Studio.changed()` writes recovery data, refreshes the UI and starts a single-shot 90 ms timer (180 ms in Eco). `refreshAudio()` calls `Playback.replace()`. `replace()` keeps queued PCM, closes the running FFmpeg producer asynchronously and starts a **new FFmpeg process with a newly built `-filter_complex` graph** at the first unsent frame (`fusion.py:1688–1700`, `transport.py:122–135`, `engine.py:465–596`). `docs/ALPHA8.md` and `docs/UPGRADE.md` already name this as the known cost. A second debounce would not help; the graph must stop being the editing unit.

**New measurement [OBS]:** time from `Popen(graph(...))` to the first 4096 bytes of PCM, 10 repetitions per case, two-core cloud VM, FFmpeg 7.0.2-static, synthetic 24 s WAVs, no audio device:

| Preview graph | Median | p95 |
|---|---:|---:|
| 2 tracks, unity, no effects | 47.0 ms | 56.8 ms |
| 8 tracks, unity, no effects | 201.8 ms | 246.6 ms |
| 2 tracks, Radio FX | 54.0 ms | 62.4 ms |
| 8 tracks, Radio FX | 197.3 ms | 240.6 ms |
| 2 tracks, 1.12× tempo + pitch lock | 622.3 ms | 644.0 ms |
| 8 tracks, 1.12× tempo + pitch lock + Radio FX | 830.1 ms | 930.3 ms |

The SDL queue capacity in `transport.py` is `BPS // 4`, or **250 ms**. `Playback.replace()` preserves what is queued, but a 622–830 ms graph start cannot refill that queue in time. That is a **likely audible gap on time-stretched material**; no physical device was available here, so this is a timing inference, not a listening result. Even the 8-track unity p95 (247 ms) leaves essentially no margin. This is the strongest performance reason to replace the engine before beta.

**What a persistent engine must change [ASSUME]:**
- Build the clip schedule separately from the audio callback. An edit publishes a new immutable schedule; the audio thread keeps running.
- Decode and time-stretch ahead on worker threads into bounded PCM buffers. Do not start a process or parse a filter graph on the edit path.
- Ramp changed gain/pan/effect parameters in the audio callback. Crossfade the old and new schedule over a few milliseconds at a structural edit boundary.
- If a requested new segment is not ready yet, keep playing the old segment or stop cleanly with a visible "Preparing…" state. Never block the UI, and never silently replace audio with a gap.

### 5.2 Executable discovery and packaging

**What is true now [OBS]:** the Python app depends on a system Python, PyQt5, NumPy, FFmpeg/FFprobe/FFplay and SDL2. Some paths come from `PATH`; others are absolute. The build only produces a Debian package, and issue **#36** shows the test harness itself breaks when the chosen interpreter is not `/usr/bin/python3`.

**Beta requirement [ASSUME]:** every helper (decoder, encoder, stem tool, downloader) must resolve from the application bundle or an explicit user setting. No absolute `/usr/bin` path may exist in code, scripts, tests or docs. A startup check should list missing tools and what still works without them: WAV/FLAC editing and export must work with no external helper.

### 5.3 Data and identity

**What is true now [OBS]:** the current project schema is version 2; a version 1 file is migrated in memory and backed up with a hard link on first save. Analysis cache keys include the source SHA-256. That is a good base, but #32–#35 and #43 show the weak spots: filesystem assumptions, path-versus-media identity, clipboard lifetime, and names not stored with cached derivatives.

**Beta requirement [ASSUME]:** a project must open even when some media is missing; library rows and clips must reference a stable media identity, not only an absolute path; every legacy save must make a verified backup by a method that works without hard links; and every derived file must keep the source's original filename in metadata. Details are in [the recode draft](02-recode-draft.md#6-file-migration) and [cache layout](02-recode-draft.md#7-cache-layout).

---

## 6. Recommended beta priorities

### P0 — fix or prove before beta [ASSUME]

1. **Data safety:** #32, #33, #34, #35. Add a migration corpus covering v1 and v2 projects, moved files, same-path relink, looped Sample Mode, missing media and save/reload.
2. **Audio edit path:** no FFmpeg graph rebuild on ordinary edits. The beta gate is measured edit-to-audio latency and zero dropouts on the Surface, not just "it plays".
3. **Portability:** no `/usr/bin` assumptions (#24, #36); reproducible Linux and Windows builds; helpers resolved from the app; WAV/FLAC editing works without optional tools.
4. **Library identity:** filename primary, embedded tag secondary (#8); original filename retained in cached stems (#43 for any derived asset shown in beta).
5. **Window at 1280×720:** no horizontal scrollbar in the inspector (#37); one clear primary action per screen (#29); the Settings/Performance/Extensions split (#39); keyboard focus and readable unchecked controls (#6).
6. **Honest diagnostics:** first-PCM and underrun counters work on real devices; tests poll instead of sleeping (#38); failed jobs can produce a sanitised report (#7).
7. **Low-power defaults:** capped background analysis; preview work separated from export; no scrub by default; clear Audio load and Battery saver state.

### P1 — after the core is stable [ASSUME]

- Preview quality profiles and optional scrub (#40).
- One-click snap-to-beat/bar, snap guide and visible snap value (#44).
- Icons + text default with optional colour tags (#41).
- Playlist/tracklist export (M3U/M3U8/TXT/CSV) and a cleaner tracklist view.
- Stem cache naming and opt-in stem workflow (#43).
- Reviewed free/CC sample catalog as link-out only (#46).
- Accessibility pass on tab order, names, focus rings and touch targets.

### P2 — not beta blockers [ASSUME]

- Beat Lab song timeline and pad workflow (#45).
- Automatic variable-tempo warping, downbeat/phrase detection and fully automatic transitions.
- Visualizer video export, marketplace/online extension installation, VST/AU hosting, accounts or cloud processing.
- Smart crates/streaming-library sync.

---

## 7. What is still unknown

- **Surface performance and energy [unknown]:** no Surface Pro 7 was connected. Cloud numbers cannot predict battery drain, sustained clocks, skin temperature or thermal throttling. A real Surface trace is a release gate.
- **Windows [unknown]:** no Windows build or audio device test was possible. WASAPI device selection, exclusive/shared mode, sample-rate changes and installer behaviour need their own matrix.
- **Real music [unknown]:** the measurements use synthetic tones and pulses. Tempo/key accuracy, stretch quality, vocal alignment and transition quality on licensed recordings remain unverified.
- **Long sessions [unknown]:** the current and proposed architectures have not been run for 60+ minutes with 8 overlapping MP3 tracks on the Surface.
- **User testing [unknown]:** no casual DJ has tried the proposed labels, layout or import flow in this pass.

---

## Sources

**Repository and issues (accessed 20 December 2026)**
- [FusionStudio repository](https://github.com/Eandab0t/FusionStudio) at `4b45db6`; local files `README.md`, `STATUS.md`, `ROADMAP.md`, `docs/RESEARCH.md`, `docs/UPGRADE.md`, `docs/ALPHA8.md`, `docs/FRONTEND_V2.md`, `docs/RELIABILITY.md`, `docs/NATIVE_PERFORMANCE.md`, `engine.py`, `transport.py`, `fusion.py`, `acquisition.py`, `manager.py`, `ui_design.py`, `ui_settings.py`.
- Issues: [#5](https://github.com/Eandab0t/FusionStudio/issues/5), [#6](https://github.com/Eandab0t/FusionStudio/issues/6), [#7](https://github.com/Eandab0t/FusionStudio/issues/7), [#8](https://github.com/Eandab0t/FusionStudio/issues/8), [#24](https://github.com/Eandab0t/FusionStudio/issues/24), [#29](https://github.com/Eandab0t/FusionStudio/issues/29), [#30](https://github.com/Eandab0t/FusionStudio/issues/30), [#32](https://github.com/Eandab0t/FusionStudio/issues/32)–[#46](https://github.com/Eandab0t/FusionStudio/issues/46).

**DJ and audio product documentation**
- Mixxx manual: [Getting Started](https://manual.mixxx.org/2.7/en/chapters/getting_started), [DJing With Mixxx](https://manual.mixxx.org/2.6/en/chapters/djing_with_mixxx), [User Interface](https://manual.mixxx.org/2.5/en/chapters/user_interface), [Library](https://manual.mixxx.org/2.5/en/chapters/library).
- Serato: [Importing Music](https://support.serato.com/hc/en-us/articles/360000067236-Importing-Music), [Preparing Your Files](https://support.serato.com/hc/en-us/articles/360000067436-Preparing-Your-Files), [Beatgrids in Serato DJ Pro](https://support.serato.com/hc/en-us/articles/202856014-Beatgrids-in-Serato-DJ-Pro), [Sync](https://support.serato.com/hc/en-us/articles/360000067735-SYNC), [Keyboard Shortcuts](https://support.serato.com/hc/en-us/articles/233087008-Keyboard-Shortcuts).
- rekordbox: [Instruction Manual 7.3](https://cdn.rekordbox.com/files/20261125175011/rekordbox7.3.0_manual_EN.pdf).
- Traktor: [Setting Up Traktor](https://docs.native-instruments.com/online-guides/traktor-pro-manual/en/setting-up-traktor), [Traktor Pro 4 Manual](https://www.native-instruments.com/fileadmin/ni_media/downloads/manuals/traktor/Traktor-Pro-4-Manual-English-170724.pdf).
- VirtualDJ: [Playlists](https://virtualdj.com/manuals/virtualdj/interface/database/playlists).
- DJ.Studio: [System Requirements](https://help.dj.studio/en/articles/8121152-dj-studio-system-requirements), [Exporting Mixes](https://help.dj.studio/en/articles/8106079-exporting-mixes), [Export page](https://dj.studio/export), [Offline Mode](https://help.dj.studio/en/articles/8637950-offline-mode).
- Ableton: [Live's CPU Meter](https://help.ableton.com/hc/en-us/articles/360019151379-Live-s-CPU-Meter), [Computer Audio Resources and Strategies](https://www.ableton.com/en/manual/computer-audio-resources-and-strategies/), [Computer Specifications](https://help.ableton.com/hc/en-us/articles/209775305-Computer-specifications-for-running-Ableton-Live).
- Audacity: [Scrubbing and Seeking](https://manual.audacityteam.org/man/scrubbing_and_seeking.html), [Audio Settings Preferences](https://manual.audacityteam.org/man/audio_settings_preferences.html), [Export your audio](https://www.audacityteam.org/manual/getting-started/export-your-audio).

**Surface Pro 7**
- [Microsoft Surface Pro 7 fact sheet (PDF)](https://news.microsoft.com/wp-content/uploads/prod/sites/562/2019/10/Surface-Pro-7-fact-sheet-10-3.pdf): Core i5-1035G4, 4/8/16 GB, 2736 × 1824 10-point touch, up to 10.5 hours advertised battery life.
- [PC Watch launch report](https://pc.watch.impress.co.jp/docs/news/1210819.html): Core i3 and i5 models are fanless (Japanese).
- [Notebookcheck Surface Pro 7 i5 review](https://www.notebookcheck.net/Microsoft-Surface-Pro-7-Core-i5-Review-More-Like-a-Surface-Pro-6-5.442851.0.html): independent specifications and test context. Vendor battery-life figures are not FusionStudio measurements.
