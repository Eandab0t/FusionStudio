# Next work
1. Validate a trusted local four-stem model, including license, hashes, size disclosure, CPU timing, cancellation, cache and real vocal quality. Add a consent-based installer only after validation.
2. Measure grid accuracy on permission-cleared real recordings against annotated beats. Compare aubio and librosa. Add lower-confidence octave proposals, downbeat correction and drift handling.
3. Test desktop sound and install on clean Debian. Use a device clock, fast seeking and continuous preview. Check long-track CPU and memory. Provide meters and clipping reports.
4. Add pinned headers, lane ordering, persistent groups, presets with intensity and order, peak normalization, curves, metronome, crossfades, recent and portable projects, then evaluate AppImage bundling.

## High priority · acquisition and conversion
Alpha 2 delivers the media manager, opt-in verified backend, queue and offline converter. Before stable release, test permission-cleared items on YouTube, Shorts, SoundCloud and Internet Archive, benchmark CPU during two downloads plus playback, evaluate approved JS dependencies and verify all three stem actions with a licensed checkpoint. Add explicit playlist review only if needed. Keep the editor operational with no installed downloader. No automatic song positioning on completion.

## Surface Pro 7 priorities
- Check touch targets, HiDPI scaling, and hardware playback on the target 4 GB or larger Debian device.
- Add annotated real-recording BPM and mix tests, then expand the gain lane to filter and EQ automation where measurements support it.
- Investigate timeline edge auto-scroll, keyboard editing of gain points, and source-offset slip before adding larger workflow changes.

## Automix follow-up

- Validate pulse and phrase estimates with annotated, authorized recordings before adding energy ordering or automatic section selection.
- Measure decoder count and memory on long chains of overlapping clips. Compare preview and export at graph boundaries before changing the SDL backend.
- Add compatible-track library filtering and locked end tracks if they save time in real mix preparation. Use the existing clip automation representation for future EQ and filter controls.

## Beat Lab

- [x] Optional native Qt workspace with project-backed patterns and shared Brick Build / Free Build steps.
- [x] Equal and transient-assisted break slicing, source overview, manual boundary correction, and row audition.
- [x] Portable ZIP kit import/export with safe path validation, sample deduplication, metadata, and optional editable pad-event patterns.
- [x] Original synthesized presets, swing, per-hit velocity/pitch/reverse, undo, loop preview, WAV output, and linked timeline insertion.
- [ ] Custom bricks and kits, deeper editing (triplets, microtiming, ratchets, and selection tools), and waveform marker handles.
- [ ] Low-latency drum pads, focus-scoped remapping, performance recording, and touch testing.
- [ ] Audition against the live mix, update existing linked renders in place, and test long sessions on the Surface Pro 7.

### Composition follow-up

The block library, pitched lanes, piano roll, scale lock, chord tools, and sixteen-bar composition workflow are available in Beat Lab. Next priorities are variable grid resolution, duration handles, pad recording, pattern arrangement, and repeatable tests on the target Surface.

### MPC sampler follow-up

- Verify sample-exact timings and tuning against independently authorized reference audio.
- Measure physical playback latency, underruns, and touch behavior on a Surface Pro 7.
- Expand editable quantization divisions, multiple saved custom banks, and free-form song ordering beyond the current A–F chain.

## Reliability follow-up

See [reliability and architecture notes](docs/RELIABILITY.md) for completed work, remaining extension and audio milestones, and hardware validation gaps.
