# Research and architecture decision · 12 December 2026

Scope: official help and written tutorial inspection, repository source and license review, local Debian experiments. No proprietary binary inspection, asset copying, hands-on DJ.Studio session or claim of watching a complete video. Screenshots embedded in the Academy pages were not reliably retrievable. Product behavior below is documented behavior, not an independent quality benchmark.

## Task trace

[Academy tutorial](https://dj.studio/academy/making-mashups) and [Mashup mode](https://help.dj.studio/en/articles/10521001-mashup-mode) describe two importantly different operations. A mix project can use a transition window to blend instrument groups. In a mashup, start a project, choose Mashup, add sources, set the musical reference via the master lane, and work freely in sample lanes. For a vocal phrase, install separation, mark the desired passage with Shift, extract the desired part to a sample lane, move it against the backing, audition, adjust tempo or automation, name and export. Moving the master does not drag all the sample lanes with it. An incorrect first beat and a changing tempo require different repairs. Avoid presenting transition generation or Harmonize as mandatory mashup steps.

## Feature matrix

P0 essential, P1 important, P2 later. S/M/L/XL are relative implementation risks. The proposal column includes future work. Read STATUS for verified coverage.

|Feature|Reference behavior|User benefit|Open options|Cost|Priority|Fusion approach|Evidence|
|---|---|---|---|---|---|---|---|
|Projects and onboarding|Home creates named mashups in folders|Get started quickly|Qt, JSON|S|P0|Single canvas, guide, recovery|[Mode](https://help.dj.studio/en/articles/10521001-mashup-mode)|
|Import and layering|Library plus master and up to ten sample lanes|Keep backing continuous|Qt model/view, FFmpeg|M|P0|16 independent lanes with drag/drop|[Lanes](https://help.dj.studio/en/articles/16770972-sample-lanes)|
|BPM, pulse, bar|Automatic analysis with correction for drift and phase|Avoid accumulating errors|aubio, librosa, Essentia|L|P0|Cached pulse, tap, manual anchor, consider variable maps|[Grid](https://help.dj.studio/en/articles/8867579-fixing-beat-grid-issues)|
|Sync and stretch|Master controls mashup tempo|Protect the reference|Rubber Band, Signalsmith|L|P0|Explicit per-clip speed ratio and phase|[Mode](https://help.dj.studio/en/articles/10521001-mashup-mode)|
|Harmonic fit|Harmonize restricted to DJ mixes|Avoid unwanted rearrangement|libKeyFinder, chroma|M|P1|Estimate and confirm tonic shift|[Mode](https://help.dj.studio/en/articles/10521001-mashup-mode)|
|Pitch|Linked or independent time and tuning|Preserve voices|Rubber Band|M|P0|Pitch multiplier and lock|[Pitch](https://help.dj.studio/en/articles/8867795-how-to-change-the-pitch-or-key-of-tracks-and-samples)|
|Vocals and instrumental|Installed extension isolates parts to editable lanes|Rearrange a vocal phrase|Demucs, ONNX|XL|P0|Local worker, whole source first, then trim|[Tutorial](https://dj.studio/academy/making-mashups)|
|Move and select|Shift selection and zoom-sensitive positioning|Keep edits predictable|Qt painter and snapshots|M|P0|Explicit snap, Ctrl group drag, split|[Mode](https://help.dj.studio/en/articles/10521001-mashup-mode)|
|Transitions|DJ mix transition templates and edit windows|Quick handoff where requested|afade, acrossfade|M|P2|Manual overlaps and fades|[Transitions](https://help.dj.studio/en/articles/8106059-transition-editor)|
|Volume and automation|Record or insert automation points|Control changes over time|FFmpeg filters, engine envelopes|L|P1|Gains and split regions first, curves later|[Fades](https://help.dj.studio/en/articles/8778805-creating-a-fade-at-the-start-or-end-of-a-mix)|
|Effects|Effect presets in transition editor|Fast preview|avfilter, LV2|M|P0|Per-clip DSP toggles|[Transitions](https://help.dj.studio/en/articles/8106059-transition-editor)|
|Audition and keys|Shortcut to hear unprocessed audio|Check processing quickly|Qt shortcuts, SDL|S|P1|Preview original and Space transport|[Keys](https://help.dj.studio/en/articles/14328430-keyboard-shortcuts)|
|Export|Mix exports include audio and richer destinations depending on mode|Deliver a complete mix|FFmpeg, LAME|M|P0|Render shared graph to local files|[Export](https://help.dj.studio/en/articles/8106079-exporting-mixes)|

## Upstream audit

All eight GitHub repositories returned source through GitHub. Commit samples are search results, not claims of tested release compatibility. Compared root manifests and documentation. Only Mixtopia was cloned and inspected locally in detail.

|Repository and sampled commit|Source, license and status|Decision|
|---|---|---|
|[Mixtopia](https://github.com/ThingsWeShouldSay/mixtopia/tree/4343b218a701e1856db3d83ac46d725a64b4d811) 4343b21|LICENSE confirms AGPL-3.0. README says development finished. CMake, scripts/fetch-deps.sh, Source/ClipTempo.h and SelfTests.cpp show pinned JUCE 8, Tracktion 3.5, libKeyFinder, automatic tempo for analyzed clips and real stretch modes.|Closest Linux editor. Strong tempo ramps, envelopes and shared engine. Needs per-clip opt-in semantics, separation and quick rack. Build requires missing CMake, ALSA, FreeType, XRandR and FFTW development files. No baseline build claimed. Preserve AGPL and history if revisiting.|
|[ClubCraft](https://github.com/beneaze/ClubCraft) 9672620|Rust Cargo workspace 0.3.5, MIT OR Apache-2.0. Library filter work. Documents HTDemucs and RoFormer, mix cues and performance decks.|Best reference for integrated separation. Avoid carrying deck UI and model stack into baseline.|
|[MixStudio](https://github.com/soulspin/MixStudio) c141cb6|MIT, Rust 0.30 beta. README and Cargo.toml. Import hardening, clip library and overlap re-alignment.|Benchmark drift correction later. Rust toolchain unavailable here.|
|[Dermixen](https://github.com/mmacy/dermixen) 8593e71|GPL-3.0-or-later, Rust 1.95 workspace 0.1, eframe, media/engine/analysis crates, docs changes.|Good modular split. Native dependencies and transition-oriented workflow increase integration work.|
|[Mixxx](https://github.com/mixxxdj/mixxx) 9110e86|GPLv2 project, CMake Qt C++, 2.6 branch integration. Deck synchronization and analysis.|Offline arrangement would require substantial product changes.|
|[Audacity](https://github.com/audacity/audacity) ab5e9a6|GPLv3 distribution with component exceptions. CMake, Muse framework and legacy tree. Waveform changes.|General editor with strong destructive and non-destructive tools. A guided beat workflow still needs integration.|
|[Ardour](https://github.com/Ardour/ardour) 048a008|GPL family, Waf build, C++ session engine, Lua region changes. [Development policy](https://ardour.org/building).|Flexible routing. Broad workstation UI and build burden. No reuse proposed.|
|[Qtractor](https://github.com/rncbc/qtractor) c34136b|GPLv2 family, Qt C++ CMake 1.7.0, JACK and MIDI sequencer. Piano-roll changes.|Linux fit, but session and MIDI controls expand setup.|
|[Tenacity](https://github.com/tenacityteam/tenacity)|Audacity-derived general editor, GitHub mirror points to Codeberg.|Same mismatch for automatic groove alignment. No code reused.|

## Library tradeoffs

- [JUCE](https://juce.com/legal/) and [Tracktion](https://engine.tracktion.com/) offer native Linux audio callbacks, edit graphs and waveform infrastructure. AGPL/commercial choices demand exact version review. Excellent for realtime edits, but the pinned dependency builds and engine lifecycle cost more here than a subprocess. [Qt](https://www.riverbankcomputing.com/software/pyqt/license) is installed and can render only visible waveform columns. SDL via FFplay uses system output and avoids another device API.
- [FFmpeg filters](https://ffmpeg.org/ffmpeg-filters.html) and [Debian build](https://packages.debian.org/source/trixie/ffmpeg) provide decoding, resampling, mix, EQ, dynamics, delay, fades, limiting, WAV, FLAC and LAME MP3. One streaming process per mix keeps the graph common. Each clip costs a decoder, reverse buffers a full clip, dynamic edits require a restart. The alternative is a persistent engine with more transport and safety work.
- [Rubber Band](https://breakfastquay.com/rubberband/license.html) offers independent pitch and time through the installed GPL-enabled FFmpeg. [Signalsmith](https://github.com/Signalsmith-Audio/signalsmith-stretch) is MIT C++ and attractive for an embedded engine. [SoundTouch](https://soundtouch.surina.net/license.html) is an LGPL alternative for lighter tempo processing. Quality depends on material. Only Rubber Band was measured, on test signals.
- [aubio](https://github.com/aubio/aubio) GPL, lightweight streaming tempo. [librosa](https://librosa.org/doc/main/generated/librosa.beat.beat_track.html) ISC, dynamic-programming beats with SciPy/Numba overhead. [Essentia](https://essentia.upf.edu/licensing_information.html) AGPL/commercial, broad MIR toolkit, separate model terms. [libKeyFinder](https://github.com/mixxxdj/libkeyfinder) GPLv3 and [FFTW](https://www.fftw.org/) GPL require native integration. The baseline uses installed NumPy FFT autocorrelation and chroma templates for portability. It is not a downbeat classifier. Benchmark those libraries against licensed human annotations before choosing a replacement.
- [Demucs](https://github.com/facebookresearch/demucs) MIT source, archived Jan 2025. [CLI](https://github.com/facebookresearch/demucs/blob/main/demucs/separate.py) supports local repo and CPU shifts. Heavy PyTorch dependencies make it optional. [Audio Separator](https://github.com/nomadkaraoke/python-audio-separator) supports MDX and RoFormer families, but its MIT wrapper does not clear weights. MDX ONNX is a plausible CPU option with [ONNX Runtime](https://onnxruntime.ai/docs/execution-providers/) MIT. [OpenVINO](https://github.com/openvinotoolkit/openvino) Apache-2.0 can accelerate supported graphs on Intel devices. RoFormer attention can increase memory pressure. Verify checkpoint size, license, checksum, conversion parity and real-time factor before adoption. No silent fallback or download.
- Analysis cache stores 25 peaks per second plus scalar estimates. Use worker threads for analysis and job control. Command arguments never pass user data through a shell. Editable project data is separate from media. No automatic arrangement, background service, account, external assistant or cloud processing.

## Decision

Build an independent GPL-3.0-only Qt application around the installed Debian stack. This favors a measurable first slice with explicit backing protection over upstream feature breadth. No Mixtopia source was incorporated. Reassess a native engine if seek latency or continuous parameter preview dominates usability testing. Reassess the tempo estimator first if licensed test material exposes frequent octave errors. No upstream application was benchmarked head-to-head.
