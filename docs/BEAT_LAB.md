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

Beat Lab uses a single step map for both editors and rounds each absolute beat position to a sample frame. It decodes each used lane once per render and wraps sample tails at the pattern boundary. A render is limited to sixteen bars, 16 lanes, and four seconds of decoded audio per lane. Qt stays on its own thread, while decoding and rendering run in the editor's worker. The WAV follows the existing timeline preview and export path. Generated timeline audio is stored under `~/.local/share/fusion-studio/beats`. Source audio is read-only and stays at its original path.

The keyboard audit for this increment covered the main-window QShortcut registry, text-field guards, and the sequencer's local Space and Enter handlers. Main editing shortcuts now require focus in the main window. The existing shortcut editor remains available in **View**. See the roadmap for pads, finer timing, custom bricks, and broader keyboard and hardware validation.

A renderer smoke benchmark on Debian 13 (Xeon Platinum 8573C) wrote a 16-second, 2,048-hit synthesized WAV in 138–224 ms over five runs. Peak renderer-process RSS was 57,948 KiB. This excludes the GUI, FFmpeg sample decoding and real audio output. The offscreen UI tests use dummy SDL audio. Physical playback, touch, and hardware benchmarks remain open.

[Beat Lab desktop capture](bench/beat-lab.png)

## Build a composition

Choose **Blocks** and set a key, scale, meter, and bar count. The meter can be 4/4, 3/4, or 6/8, with up to 16 bars. The header shows bar and beat positions. BPM changes preserve step positions. Meter changes preserve the absolute sixteenth-note positions and can expand the bar count. Select a drum or instrument from the searchable library, audition it, then add a lane or drag the sound to a step.

Use **Piano roll** to place MIDI-pitched notes for the selected instrument. Scale lock limits placement to the selected scale. A chord is multiple editable pitches at one step; its notes share a duration and hit settings. **Add chord** uses the selected row as its root. **Add progression** places one diatonic chord per bar from the cursor bar and extends the pattern when needed. Choose a seven-note scale for progressions. Use **Hit settings** for velocity, duration, pitch, direction, and pan.

The library’s kicks, snares, hats, clap, bass, piano, bell, and pluck are synthesized in the app. No audio pack is required. Use **Samples / Free Build** for the original waveform overview, manual boundaries, and break chopping. You can combine chopped lanes with pitched instruments in the same pattern. The metronome is audible only in preview. WAV export and Send to timeline render the composition without the click.

The grid supports arrow navigation, Enter/Space placement, Delete, and Ctrl+C/V/D/Z with focus on the grid. Library search keeps its normal text shortcuts. Existing Fusion Studio shortcuts remain managed from the main window. The native sequencer uses the same worker and transport as the previous Beat Lab. The fixed sixteenth-note grid, shared duration per chord, and offline preview render keep the editor small. Live pads and recording, tempo-preserving slice stretching, independent song arrangement blocks, and MIDI exchange are follow-up work.

[BAP Studio’s Amen Break Maker](https://bap.studio/amen-break-maker/) places tempo and bar controls beside transport and reveals chord/scale controls through its Melody view. Fusion Studio uses the same discoverability idea with a persistent transport and a separate view over the same editable events.

[Previous Beat Lab](bench/beat-lab.png) · [Composition blocks](bench/beat-composition-blocks.png) · [Piano roll](bench/beat-composition-piano.png)

A synthetic 16-bar, five-lane composition at 174 BPM rendered 973,241 frames in 346 ms. Peak renderer-process RSS was 61,400 KiB in the Debian development environment. This run excludes hardware audio, sample decoding, and the GUI.
