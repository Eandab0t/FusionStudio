# Beat Lab

Enable Beat Lab in **File → Optional tools**, then open **File → Beat Lab**. It runs locally and uses the existing installation. Disabling the tool takes effect immediately and keeps your project patterns and generated audio.

1. To get started, load Breakbeat, House, or Half-time. The three starter sounds are synthesized in Fusion Studio. No recordings or external sample packs ship with this feature.
2. In **Blocks**, click a step to place or remove a hit. With keyboard focus on the grid, use the arrow keys to navigate and Space or Enter to toggle a cell. In **Rhythm bricks**, drag a brick onto the grid or choose it and click a step. A brick edits up to four adjacent steps. Switch modes to edit the same hits individually.
3. **Add / replace sample** imports audio into a row. **Chop break** turns the first 30 seconds into sample rows using equal divisions or nearby transients. Select a row to see the source overview, audition it, or enter new slice boundaries. Each slice can play up to four seconds. To recover a moved sample, select its row and replace the source.
4. Change BPM, swing, or pattern length. **Use project BPM** copies the current project tempo. **Hit settings** edits the selected hit's velocity, pitch, and direction. Pitch behaves like a sampler and also changes hit duration.
5. **Preview** plays the rendered beat through the normal transport. Loop preview supports patterns up to 30 seconds. **Export WAV** writes 44.1 kHz, 16-bit stereo and requires a new filename.
6. **Save pattern** stores the editable pattern in the current project. Save the Fusion Studio project to keep it. **Send to timeline** places a rendered version at the project cursor captured when Beat Lab opened. Select that clip and reopen Beat Lab to edit the source pattern. Sending it again creates a new clip. Existing renders remain independent.

## Design and verification

[BAP Studio](https://bap.studio/amen-break-maker/) pairs break chopping with immediate exploration of rhythmic variations. [Hydrogen](https://hydrogen-music.org/documentation/manual_1.1/manual_en_chunked/ch09s02.html) and [FL Studio](https://www.image-line.com/fl-studio-learning-content/fl-studio-online-manual/html/channelrack.htm) demonstrate the instrument-per-row step grid. [Ableton Simpler](https://www.ableton.com/en/manual/live-instrument-reference/) illustrates the value of combining quick automatic slicing with manual correction.

Beat Lab uses a single step map for both editors and rounds each absolute beat position to a sample frame. It decodes each used lane once per render and wraps sample tails at the pattern boundary. Individual patterns/takes are limited to sixteen bars; a song arrangement can be up to 32 bars. The renderer holds a full stereo mix buffer in memory, so the 32-bar ceiling is a deliberate resource bound, not a performance guarantee. Renders also retain the existing limits of 48 lanes and four seconds of decoded audio per lane. Qt stays on its own thread, while decoding and rendering run in the editor's worker. The WAV follows the existing timeline preview, export and Studio insertion path. Generated timeline audio is stored under `~/.local/share/fusion-studio/beats`. Source audio is read-only and stays at its original path.

The keyboard audit for this increment covered the main-window QShortcut registry, text-field guards, and the sequencer's local Space and Enter handlers. Main editing shortcuts now require focus in the main window. The existing shortcut editor remains available in **View**. See the roadmap for pads, finer timing, custom bricks, and broader keyboard and hardware validation.

A renderer smoke benchmark on Debian 13 (Xeon Platinum 8573C) wrote a 16-second, 2,048-hit synthesized WAV in 138–224 ms over five runs. Peak renderer-process RSS was 57,948 KiB. This excludes the GUI, FFmpeg sample decoding and real audio output. The offscreen UI tests use dummy SDL audio. Physical playback, touch, and hardware benchmarks remain open.

[Beat Lab desktop capture](bench/beat-lab.png)

## Build a composition

Choose **Blocks** and set a key, scale, meter, and bar count. The meter can be 4/4, 3/4, or 6/8, with up to 16 bars. The header shows bar and beat positions. BPM changes preserve step positions. Meter changes preserve the absolute sixteenth-note positions and can expand the bar count. Select a drum or instrument from the searchable library, audition it, then add a lane or drag the sound to a step.

Use **Piano roll** to place MIDI-pitched notes for the selected instrument. Scale lock limits placement to the selected scale. A chord is multiple editable pitches at one step; its notes share a duration and hit settings. **Add chord** uses the selected row as its root. **Add progression** places one diatonic chord per bar from the cursor bar and extends the pattern when needed. Choose a seven-note scale for progressions. Use **Hit settings** for velocity, duration, pitch, direction, and pan.

The library’s kicks, snares, hats, clap, bass, piano, bell, and pluck are synthesized in the app. No audio pack is required. Use **Samples / Free Build** for the original waveform overview, manual boundaries, and break chopping. You can combine chopped lanes with pitched instruments in the same pattern. The metronome is audible only in preview. WAV export and Send to timeline render the composition without the click.

The grid supports arrow navigation, Enter/Space placement, Delete, and Ctrl+C/V/D/Z with focus on the grid. Library search keeps its normal text shortcuts. Existing Fusion Studio shortcuts remain managed from the main window. The native sequencer uses the same worker and transport as the previous Beat Lab. The fixed sixteenth-note grid, shared duration per chord, and offline preview render keep the editor small.

### Song arrangement

Choose **Arrangement** and drag take A–F onto a song track at a bar. Blocks link to the take in the current Beat Lab pattern, so editing that take changes every linked block. Blocks can be moved between tracks, resized from one to sixteen bars, duplicated or deleted; blocks on the same track cannot overlap. Use the **Bars** control to extend the song beyond 16 bars (up to 32), and **Loop** start/end to mark a loop range. Arrangement edits share Beat Lab undo/redo. Preview, WAV export and **Send to timeline** render the expanded arrangement through the existing Beat Lab renderer; Studio receives an ordinary rendered clip. A missing or empty take is marked and prevents rendering with an explanation.

The editable arrangement is stored additively in the existing project `beat_patterns` data. Old patterns without an arrangement continue through the original pattern/Chain A–F path. `.fskit` files can carry take slots and the optional song arrangement; imported older kits without that field remain valid. Kit arrangements reference their included A–F patterns and reject missing slots, unsafe lengths and overlapping blocks.

[BAP Studio’s Amen Break Maker](https://bap.studio/amen-break-maker/) places tempo and bar controls beside transport and reveals chord/scale controls through its Melody view. Fusion Studio uses the same discoverability idea with a persistent transport and a separate view over the same editable events.

[Previous Beat Lab](bench/beat-lab.png) · [Composition blocks](bench/beat-composition-blocks.png) · [Piano roll](bench/beat-composition-piano.png)

A synthetic 16-bar, five-lane composition at 174 BPM rendered 973,241 frames in 346 ms. Peak renderer-process RSS was 61,400 KiB in the Debian development environment. This run excludes hardware audio, sample decoding, and the GUI.

## MPC sampler

Open Beat Lab and leave **Sampler** enabled above the timeline. Use **Import Amen source** to load a lawful four-bar, 140 BPM source from disk. The first import into a blank composition sets tempo to 165 BPM, four bars, 4/4, no swing and 1/16 quantization. **Add Amen loop** places the eight half-bar chops in order. Import other audio by dropping a local file on the sampler, assigning a file to the selected pad, or chopping a break across the current bank.

Bank A is reserved for the Amen reconstruction. Bank B contains synthesized percussion; C and D contain the existing bass, synth and melodic voices. Bank E accepts your own samples. Drag a pad to a column to place its event. Pad parameters apply to that pad’s sequence lane. **Fit** follows the project’s tempo using repitch. **Warp** uses FFmpeg tempo stretching to preserve pitch. **Gate** releases an audition when its pad key is released. **Loop** sustains live pad auditions until release when Gate is enabled, and can repeat a sample into a longer event. **Trim pad** adjusts source start and length without modifying the WAV. The eight half-bar pads share a choke group.

Use **Pad keys** to enable the displayed 4×4 keyboard map. Enter toggles Record, Space controls preview, and Escape leaves pad mode. Remap checks for duplicate assignments. Text and spinbox input keep their normal keys. Grid editing shortcuts remain scoped to the sequencer, including Alt+Left/Right for moving blocks and Ctrl+Z for undo. **Repeat bar** appends a copy of the selected bar. **Hit settings** adjusts duration, velocity, tuning and pan for a placed pad event.

Record captures hits against a 1/16, 1/8 or 1/4 grid, or retains fractional timing with quantization off. Overdub loops a snapshot of the current pattern as backing and adds new hits to the take. A–F takes share the kit and the tempo. **Chain A–F** plays and exports nonempty takes in order, up to 16 bars total. The sampler is collapsible to make room for the grid and piano roll.

### Portable sample kits

Use **Import kit** to load a `.fskit` ZIP into the existing pad banks, then choose one of its starter patterns and select **Load pattern**. If the kit contains a saved A–F song, select **Load song**. **Export kit** writes assigned banks, populated A–F takes and any song arrangement. WAV sources are stored once per content hash, so pads sharing a source do not duplicate it. Kit metadata includes creator, description, source attribution and license; pads retain category, original tempo and source-slice boundaries.

Import validates archive paths and sample references before extracting anything. It rejects traversal, links, oversized entries, malformed pattern data and missing WAV members. Samples are placed under `~/.local/share/fusion-studio/kits` with content-hash filenames; the input archive and original audio remain unchanged. The format is documented in `kit.json` and implemented by `kitpack.py`.

### Amen source and accuracy

BAP Studio credits a four-bar, 140 BPM recording attributed to gowers. Freesound lists [140 Bpm Amen Break Original (Processed)](https://freesound.org/people/gowers/sounds/202537/) as CC0 and offers the full WAV after sign-in. A CC0 label on an upload does not establish rights to audio the uploader did not own. The project ships no Winstons audio, BAP Studio downloads, or replacement drums in Bank A.

The 16 names, keyboard mapping, tempo behavior, half-bar divisions, and shared choke follow the [published Groove description](https://bap.studio/grooves/amen-chops/). The original service’s sample-exact trim points, ghost-note boundaries, and per-pad tuning have not been verified. The initial single-hit cuts are a reconstruction and can be edited. The acceptance test uses an original synthetic recording to validate slice geometry, timing and audition rather than making an audio-identity claim.

[Native sampler and sequencer screenshot](bench/mpc-sampler.png)
