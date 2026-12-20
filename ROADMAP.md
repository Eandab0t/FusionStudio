# Fusion Studio roadmap

This is the authoritative current product and engineering plan. `STATUS.md`, release notes, and `docs/RELIABILITY.md` retain historical validation and known limits; they are not parallel roadmaps. Status below reflects code/documentation review at main tree `2aa932ee967de81ddec942b10af2514f489eca10` (commit `4b45db6f8746760d49a04874b8411c14906ae80e`). “Implemented” means code exists, not that hardware or real-recording acceptance has passed.

## Product direction

Make the local, offline-first workflow from songs and samples to a polished, editable mix unusually short and reliable on modest Linux hardware. Keep native Qt, Python orchestration, FFmpeg/Rubber Band rendering, NumPy analysis, and SDL output. Prefer reviewable, undoable proposals and normal editable clips/events. Do not become a general-purpose DAW, add cloud/AI dependencies, or replace working components without measurements.

## Current implementation audit

| Area | Verified state | Evidence / remaining gap |
|---|---|---|
| Multitrack editing, clip split/trim/move, gain/fades/effects | Implemented, partial | Core timeline and shared preview/export graph exist; slip editing, batch edits, richer automation and markers remain. |
| BPM/key analysis, constant-tempo Beat Sync | Implemented, constrained | Cached waveform envelope, BPM/phase confidence, key estimate, half/double-time proposals and bounded Rubber Band tempo/pitch changes exist. Confidence is heuristic and depends on material. |
| Song Sync | Implemented, constrained | Reviewable per-clip constant-tempo and key proposals, original/after audition, reversible apply; likely drift is flagged. No persistent beat maps, variable-tempo warp, reliable downbeat or phrase detection yet. |
| Beat Lab / sampler / kits | Implemented, partial | Synthesized kits, slicing, per-hit controls, linked A–F pattern-block song arrangements (up to 32 bars), project persistence, and safe `.fskit` exchange exist. Loop markers are stored but do not yet audition/export a loop-only range; per-edge resizing and low-latency performance recording remain. |
| Transitions / automation | Implemented, partial | Beat-length overlaps, equal-power crossfades, declick, gain and tone automation exist. General EQ/filter lanes and reusable transition macros remain. |
| Album Studio | Implemented, first expanded slice | Album Maker now opens an album workspace for imported audio and project media, editable/reorderable tags, saved `.falbum` projects, cropped cover art, verified tagged copies, M3U8/CUE/ZIP and separate/continuous output. Master normalization/crossfade are available. Quod Libet/VLC GUI playback validation and more player-specific format coverage remain. |
| Stems / media | Implemented, optional | Local media tooling, cached stem separation and quality indicators exist. Model checkpoint licensing and real vocal-quality validation remain release gates. |
| Project reliability | Implemented, partial | Atomic writes, schema migration, recovery and missing-media handling exist. Recent-project workflow and collect/portable-project export remain. |
| Diagnostics / Eco / waveform rendering | Implemented, unverified on target | Performance tools and waveform caches exist. Matched Surface battery/AC endurance, physical latency, sustained thermals and touch remain unverified. |
| Visualizer | Partial / verify | A visualizer workspace exists; confirm audio-reactive input and video export end-to-end before treating the subsystem as complete. |

Do not reopen as missing features: transient slicing, manual sample boundaries, piano roll, pitched Beat Lab lanes, scale/chord tools, 16-bar individual patterns/takes, per-hit velocity/pitch/reverse, linked timeline insertion, command palette, shortcut remapping, touchscreen workspace, Automix, Smart Sync, diagnostics, or portable kits. Improve these in place where the acceptance work below identifies a real gap.

## Milestone A — Editable beat maps and full-song sync (active)

**Goal:** Make a song’s source-time-to-musical-beat relationship persistent and manually repairable. Automatic maps remain proposals. No variable-tempo synchronization is complete until rendered audio is checked across the full overlap.

| ID | Deliverable / current state | Dependencies | Acceptance criteria |
|---|---|---|---|
| ARCH-001 | Persistent `BeatMap`: ordered source-time / beat anchors with confidence and a defined downbeat; absent maps continue to use legacy BPM/offset fields. **Foundation complete:** validation, project persistence, manual anchor editing, legacy grid derivation, and undoable downbeat correction. **Remaining:** comprehensive project-load fixture coverage and map-aware synchronization proposals. | Existing project migration, clip source coordinates, undo stack | New map round-trips in save/reopen; v1/v2 projects without maps open unchanged; invalid/non-monotonic anchors are rejected; anchor edits are one undoable action; source files stay untouched. Current focused checks pass; full loader fixture coverage remains open. |
| SYNC-001 | Editable grid: place, move, delete anchors; set/reset downbeat; show local BPM and map confidence; visualize drift against the reference. | ARCH-001, waveform viewport | Synthetic constant and ramped-tempo fixtures show expected anchor positions; manual correction updates the displayed grid immediately and persists. Low-confidence spans are visibly flagged. |
| SYNC-002 | Full-song analysis: estimate local tempo, half/double interpretation, beat phase and confidence without overwriting manual anchors. | Existing cached envelope/NumPy rhythm analysis | Synthetic tests cover 100/120 BPM, phase offset, half/double, silence and gradual ramps; report beat-position median/p95 error and drift at 30/60/180 s against authored grids. |
| SYNC-003 | Reviewable reference/follower proposals consume beat maps; reference remains unchanged; per-clip approve/reject, undo/redo, and old constant-tempo fallback remain. | ARCH-001, existing Smart Sync, Beat Alignment | Reference state is byte-for-byte unchanged; proposal previews can be cancelled; apply/revert preserves source coordinates and project reopen. |
| SYNC-004 | Variable-tempo rendering through installed Rubber Band / FFmpeg, preserving pitch. **Not complete until proven.** | SYNC-001–003; renderer mapping and cached offline result as needed | Render two generated tracks with known tempo ramps. Measure alignment error at multiple points through the entire overlap; no sustained drift or boundary clicks; preview/export positions and duration agree; repeatable render and undo/reload checks pass. Also audition authorized real recordings. |
| SYNC-005 | Phrase/downbeat markers and phrase-aware alignment; markers remain editable, never silently inferred as facts. | Reliable beat map and annotated corpus | Correctly distinguish known synthetic bar/downbeat fixtures; on real recordings show confidence and allow correction; proposal labels do not claim detected phrases when only grid arithmetic is used. |

Rubber Band is already available through the existing FFmpeg processing path. First prototype with that path and compare pitch/timing output; add no DSP dependency unless this fails measurable quality/performance criteria. Preserve pitch during tempo correction; keep any key change independent and reviewable.

## Milestone B — Daily editing friction

Do small independent items after or alongside map work only when they do not delay synchronization correctness. Existing functionality is checked before implementation.

| ID | Deliverable / current state | Dependencies | Acceptance criteria |
|---|---|---|---|
| QOL-001 | One-key bounded audition around selection/transition/edit. **Partial:** Beat Alignment has before/after loop audition. | Existing transport audition | One command auditions a bounded region and restores exact transport position/state; warm start target ≤150 ms on Surface, measured acoustically before claiming. |
| QOL-002 | Non-destructive slip editing under fixed clip edges. **Missing.** | Existing `src`, snapping, undo | Slip changes source offset only; optional beat/transient snap; one undo restores exact clip. |
| QOL-003 | Saved offline library filters for BPM, key/Camelot, confidence, duration, tags, analysis/stem state. **Partial:** searchable library exists. | Existing media metadata | Saved filters persist, combine explicit predicates, work offline, and update after analysis/import. |
| QOL-004 | Context-ranked command palette. **Partial:** Ctrl+K palette exists. | Existing action registry | Selected-context actions rank first; keyboard-only operation works; destructive actions state undo/confirmation behavior. |
| QOL-005 | Recent projects and collect/portable project assistant. **Partial:** project recovery/missing-media handling exist. | Existing fingerprinting, atomic save, safe archive patterns | Collected project opens offline after source paths are moved; hashes/media references validate; original files remain untouched. |
| QOL-006 | Boundary fades/declick defaults. **Partial:** edge declick and transition fades exist. | Existing renderer | Synthetic cut fixtures show no boundary discontinuity above chosen threshold; override remains visible. |
| QOL-007 | Batch clip inspector edits. **Missing.** | Existing multi-selection, one-edit undo | Gain, pitch, fades, color and supported FX apply to N clips as one undoable action without altering unselected clips. |
| QOL-008 | Keyboard-accessible automation point editing. **Partial:** gain keyframe table exists. | Existing automation model | Add/move/delete/numeric edit all points without pointer; keyboard regression test covers focus and text entry. |
| QOL-009 | Named timeline markers/regions. **Missing.** | Timeline time model, project persistence | Add/rename/move/delete/jump next/previous; undoable; export marker list as CSV/text. |
| QOL-010 | Freeze/consolidate selected processing with unfreeze provenance. **Missing.** | Offline graph, project links, fingerprints | Render aligns sample-accurately with source graph; 8-track fixture measures CPU reduction; unfreeze restores exact editable state. |
| QOL-011 | Album Maker / Album Studio. **Implemented:** arrangement-range rendering remains; standalone album project supports imported audio/project media, editable and bulk tags, artwork crop/embed, saved/reopened manifests, verified copies, M3U8/CUE/ZIP, continuous master, crossfade and loudness normalization. | Existing FFmpeg graph, shared background jobs, Mutagen, versioned JSON persistence | Generated WAV/MP3/FLAC/M4A/Ogg/Opus fixtures retain identical decoded samples after metadata changes; supported embedded art round-trips; project/reorder/playlist/CUE/ZIP and cancellation tests pass; Quod Libet/VLC interactive verification remains a target-system release check. |

## Milestone C — Performance, power, and robustness

| ID | Deliverable / current state | Dependencies | Acceptance criteria |
|---|---|---|---|
| PERF-001 | Matched target-device benchmark protocol. **Diagnostics exist; matched Surface runs incomplete.** | Built-in diagnostics | Five matched battery/AC/Eco runs per workload, same project/display/device/actions; report median/p95/max, process-tree CPU/RSS, clocks, temperatures, energy, underruns. |
| PERF-002 | Bounded waveform tile/cache accounting. **Raster cache exists; cap/hit-rate gate open.** | Existing waveform tiles | 100-track stress project respects explicit cache cap and ≥99% warm hit rate while scrolling. |
| PERF-003 | Adaptive queue profiles for ordinary timeline vs. live pads. **Not validated on physical device.** | Existing SDL queue counters | Loopback measurement from action to output; three profiles; 30-minute normal playback has zero underruns on target. |
| PERF-004 | Persistent playback-worker experiment. **Hypothesis only.** | PERF-001 baseline | Prototype only if measured seek/regraph p95 exceeds target; integrate only with ≥30% p95 improvement and no preview/export mismatch. |
| PERF-005 | Freeze/consolidate heavy sections. See QOL-010. | QOL-010 | Same gate as QOL-010. |
| PERF-006 | Prepared stems preferred; no mandatory real-time separation. **Policy exists; target stress test open.** | Existing stem cache/job queue | Stem processing is opt-in, cancellable and does not add playback underruns in stress test. |
| PERF-007 | Foreground job priority (audio/UI before analysis/stems). **Bounded shared processing slots and per-job cancellation are implemented; OS-level priority/yielding and target stress evidence remain.** | Existing jobs and Eco settings | Independent jobs overlap up to two processing slots (one in Eco); project editing and playback stay responsive; cancellation remains isolated; sustained playback shows no added underruns on target hardware. |
| PERF-008 | No native rewrite without evidence. **Policy.** | Profiled hot path | A candidate must show >2× kernel and ≥20% end-to-end user-visible improvement before integration. |
| PERF-009 | PipeWire output prototype only if SDL misses measured physical latency target. **Deferred.** | PERF-003 | A/B loopback latency and underrun data justify backend; no framework change on theory alone. |
| PERF-010 | Avoid mmap/proxy assets unless measured memory/I/O warrants them. **Deferred.** | Process-tree profiling | Consider only if traces attribute >10% RAM or repeated I/O stalls to current cache/decode path. |

## Milestone D — Mixing, creative tools, and visuals

These proposals must resolve into normal editable clips, Beat Lab events, or automation and must not outrank sync correctness or project reliability.

| ID | Item | Status / dependencies | Acceptance criteria |
|---|---|---|---|
| ADD-001 | Break Surgeon | Later; existing transient slicing and per-hit controls | Same seed reproduces pattern; variation 0 leaves event order/content identical; every slice remains editable. |
| ADD-002 | Amen Morph | Later; ADD-001 / Beat Lab events | Macro renders to normal events; all generated events independently undoable/editable. |
| ADD-003 | Rhythmic Mutation | Later; Beat Lab selection/timing | Deterministic transforms with seed; preview/commit/revert; committed data is ordinary events. |
| ADD-004 | Vocal Stack Builder | Later; stems/pitch/clip graph; formant option only after validated | Creates standard clips; bounded shifts; clipping and formant tests. |
| ADD-005 | Call-and-response slicer | Later; markers/slicer | Editable phrase boundaries, source attribution, no source writes. |
| ADD-006 | Transition Macros | Later; existing fades plus future generalized automation | Applying creates visible, editable automation points; undo restores prior transition. |
| ADD-007 | Energy contour arranger | Later; phrase/section data and smart filters | Suggests ≥3 candidates with reasons; does not alter arrangement without Apply. |
| ADD-008 | Beat-reactive visual graphs | Partial workspace; verify runtime/export first | Real audio features drive preview; deterministic offline frames; 720p30 without starving playback. |
| ADD-009 | Stutter Printer | Later; existing sample mode/clip duplication | Produces beat-accurate editable repeats from 1/2–1/64 beat; no real-time DSP required. |
| ADD-010 | Capture Last Jam | Later; prepared pad scheduler and event recording | Fixed bounded memory; captured events editable; timing error ≤ one scheduler quantum. |
| ADD-011 | Stem Constellation | Later; prepared stems + library filters + Smart Sync | Preview candidate combinations with stated stretch/pitch amount; commit creates normal clips; no realtime separation. |
| ADD-012 | Controlled Chaos | Later; Beat Lab selection and deterministic transforms | Offers several alternatives; A/B choose/undo; bounded transforms and reproducible seed. |

## Milestone E — Release gates

- **TEST-001 Audio correctness:** permission-cleared/generated fixtures with authored beat, tempo ramp, key, transients and loop boundaries; validate phase, drift, fades, pitch, peak and deterministic exports.
- **TEST-002 Beat-grid corpus:** ≥100 authorized excerpts across electronic and live/percussive material; report BPM error, octave error, downbeat error, beat-position median/p95, 30/60/180 s drift and manual-review rate.
- **TEST-003 Surface endurance:** 30-minute 1280×720 native-scale playback/edit runs on battery, AC and Eco; record process-tree CPU/RSS, clock, temperature, energy, underruns, seek and paint latency.
- **TEST-004 Physical audio latency:** measure user/pad action to loopback output; do not infer acoustic latency from dummy SDL or UI event timing.
- **TEST-005 Project stress/recovery:** 2/8/32/100 tracks, many clips/automation points; save/reopen/export twice; interrupt saves and confirm a complete old or new project survives.
- **TEST-006 UI/device:** compact and high-DPI tests, real touchscreen target sizing/gestures, keyboard-only access, both X11/Wayland where available.
- **LIC-001 Dependency BOM:** direct packaged dependencies, versions, licenses and notices.
- **LIC-002 Model manifest:** source, hash, size, software and checkpoint/weight license, redistribution policy. Unknown checkpoint rights block bundling.
- **LIC-003 Media boundary:** downloader stays optional; authorized-source wording and local editing remain usable offline.
- **LIC-004 Addon trust:** preserve trusted registration; do not execute arbitrary third-party Python/themes.
- **LIC-005 Plugin hosting:** VST/LV2/CLAP hosting is not a 1.0 requirement.

Surface performance budgets are provisional targets, not achieved claims: warm launch ≤3 s; idle RSS ≤200 MB; two-track process-tree RSS ≤350 MB; zero underruns in 30-minute normal playback; warm transition audition ≤150 ms; input-to-paint p95 ≤16.7 ms where compositor/display permits; full repaint p95 ≤33 ms. Physical Surface results must be reported separately from VM/offscreen results.

## Sequence

1. **Active:** ARCH-001 foundation is implemented on `feature/editable-beatmaps`; complete loader-level legacy/round-trip coverage, then proceed to SYNC-001/002 local analysis and map confidence.
2. SYNC-001/002 local map visualization and confidence, with synthetic/corpus measurements.
3. SYNC-003 map-aware review and undo; retain legacy constant-tempo path.
4. SYNC-004 variable-tempo rendering prototype and full-overlap audio validation. No release claim before its gate passes.
5. QOL-001/002/005 and reliability work that directly shortens mix preparation.
6. PERF-001/003/007 matched physical performance work; pursue PERF-004/009 only on evidence.
7. Mixing completion, project portability, visuals and later creative ADD items.
8. Debian packaging, license closure, high-DPI/touch/recovery and 1.0 release gates.
