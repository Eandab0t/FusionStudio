# 0.1.0-beta1 candidate

- Prepare the first beta package from current main.
- Report cancelled media analysis as Cancelled in the Media Manager instead of Failed.
- Reset source timestamps before continuous album crossfade and loudness processing to stabilize output duration.
- Keep the Debian package version, diagnostics report version, and installed release notes aligned.
- Beta candidate verification is through the Debian 13 GitHub Actions build; hardware behavior still needs user testing.

# 0.1.0-alpha11 candidate

- Expanded Album Maker into Album Studio with saved `.falbum` projects, missing-media relinking, audio/project-media import, reorderable track metadata, bulk edits and cropped cover artwork.
- Added Mutagen-based metadata and cover embedding for MP3, FLAC, MP4/M4A, Ogg/Opus, WAV and AIFF; writes verified exported copies while preserving source files and decoded audio.
- Added M3U8/CUE generation, portable album folders/ZIP, optional continuous master, crossfade and loudness normalization. Existing arrangement-range rendering remains available.
- Added asynchronous metadata scanning/export, format/interoperability documentation, license attribution and focused album round-trip tests.

## Previous candidate

# 0.1.0-alpha10 candidate

- Add Album Maker for ordered timeline ranges, continuous album masters, metadata tagging, and background WAV/MP3/FLAC rendering.
- Replace the shared editor-job cancellation/callback slot with independent tracked tasks and a shared two-slot processing budget (one in Eco); editing/playback stay available while tasks run.
- Add focused album rendering, dialog and overlapping-job regression coverage.

# 0.1.0-alpha9 candidate

- Persist validated source-time / musical-beat maps with clips; allow manual anchor and downbeat edits in Beat Alignment while preserving old project behavior.
- Refine the native graphite interface with consistent focus, selection, list, splitter, slider and toolbar states.
- Fix inspector width behavior so controls remain visible without a horizontal scroll strip at 1280×720.
- Keep the existing Qt/Python, FFmpeg/Rubber Band, NumPy and SDL playback architecture. Matched synthetic workstation probes did not demonstrate a performance or battery benefit from rewriting it.

# 0.1.0-alpha8 candidate

- Add validated, reusable Beat Lab `.fskit` import/export with content-hash deduplication and editable starter patterns.
- Add a local builder for user-authorized sample kits; keep supplied recordings and derived packs out of the application package.
- Preserve the current SDL2/FFmpeg preview path and its existing single-shot live-edit coalescing.

# 0.1.0-alpha7 candidate

- Update the visible playhead on each transport tick, with independent meter pacing.
- Consolidate Settings and add a dedicated Addon Manager.
- Add reviewable Smart Sync constant-tempo proposals and flag suspected drift.

# 0.1.0-alpha6

- Add the graphite workspace, resizable Studio layout, and categorized settings.
- Add Beat Lab arrangements, waveform-based Beat Alignment, and an optional audio visualizer with MP4 export.
- Preserve the production audio engine and the export dialog fixes.

# 0.1.0-alpha3

- Cache rasterized waveform tiles and limit timeline drawing to damaged regions.
- Include hardware and timeline diagnostics in the Debian package.
- Document the native performance investigation and reproducible benchmarks in docs/NATIVE_PERFORMANCE.md.

# Unreleased changes

- Add the Beta 5 rack layout with transport, timeline and a collapsible inspector.
- Fix export to filesystems without hard links and validate export ranges.
- Add optional clip edge de-clicking, filter automation, portable project loading and a reproducible production benchmark.
- Improve checkbox contrast and offer an issue draft for media failures.

- Searchable shortcuts and command palette, saved workspace layouts, accessible clip selection, and appearance preferences.
- Persistent clip and lane colors, numerical gain editing, and Hold interpolation.
- Reduced zoomed-out grid rendering and added an original SVG icon with 16 and 32 px launcher variants.

- Editable Automix draft with tempo and key review, rendered mix level check, and copyable tracklist.
- Playback drains queued audio when an edit removes the remaining timeline and handles partial PCM reads.
- Native Qt workspace with a collapsible library, pinned timeline guides, a peak meter, and Eco mode.
- Bounded SDL2 playback, faster seeking, and buffered short loops.
- Beat-matched transitions, equal-power crossfades, and Camelot key display.
- Sample Mode, clip-edge indicators, gain keyframes, and fade presets.
- Optional downloader and CPU stem separator setup with project recovery after restart.

# 0.1.0-alpha1
First independent Debian evaluation package. Includes local import and analysis, arrangement, shared render and preview graph, effects, experimental Demucs adapter, project recovery, desktop entry and reproducible build scripts. See STATUS.md for evidence and limits.

# 0.1.0-alpha2
Adds Download Media, background manager, optional pinned yt-dlp setup, local FFmpeg conversion, video/audio library decoding, selection-based import, history and permission-aware acceptance tests. Source project format remains version 1.

## Beat Lab development branch

- Added optional Beat Lab, a shared brick and step editor, sample chopping, looped preview, project patterns, and linked timeline clips.
- Scoped main editing shortcuts to the main window.

- Added manual and opt-in automatic checks for newer commits on the private main branch.

- Redesigned Beat Lab around composition blocks, original instruments, a piano roll, and diatonic chord tools.

- Added the native 16-pad sampler, local Amen-source reconstruction, sample controls, live overdub, and A–F pattern chaining.

- Added a settings hub, extension discovery, schema backups, persistent content-based analysis caching, media recovery guidance, Beat Lab jam isolation, and finer timeline snapping.
# 0.1.0-alpha12 candidate

- Adds a reviewed, link-out Prefabs source catalog with local manual import and visible licensing notes, including a CC BY-NC non-commercial warning.
- Adds an editor Jobs view with per-task progress, cancellation, completion history and output reservations; existing work continues in background workers.
- Adds a persistent linked Beat Lab song arrangement timeline up to 32 bars with project and `.fskit` persistence.
- Adds the modular Settings/Performance/Extensions organization, user-extension lifecycle, low-power preview controls and developer test interpreter fixes.
- Candidate package is not a stable release; physical Surface Pro 7 battery, thermal, audio-device and touchscreen validation remain open.
