# Alpha 4 candidate evidence

See [Alpha 4 performance](docs/ALPHA4_PERFORMANCE.md) for measured decoder CPU changes, energy diagnostics and the Surface test protocol.

# Alpha 1 release evidence

Debian 13.7 amd64 workspace, system Python 3, NumPy 2.2.4, Qt 5, FFmpeg 7.1.6. None of these checks ran on the user's laptop. No public repository or release was created. Baseline 1d1aa46, audio 79c84ec, desktop ffd296e. See tag v0.1.0-alpha1 for the release tree.

## Reproduce with scripts/check.sh

- Baseline opens an offscreen Qt widget, processes a single tone through Rubber Band, encodes MP3 and uses FFplay with SDL dummy output.
- Ten automated tests pass. Synthetic 12-second MP3s combine measurement tones with regular short impulses. Detected 100 and 120 BPM with 0.15 s phase on each. The 100 → 120 stretch preserved a 440 Hz tone within 2 Hz (441.25 Hz measured), and the test checks for pulses within about 41 ms of expected beats. Separate octave pitch test uses 880 ±5 Hz. A correction test verifies half and double arithmetic. No claim of tempo accuracy on commercial recordings.
- Tests cover corrupt media rejection, delayed onset, stereo peak bound 0.97 with 16 overlapping decoders, seek range, source-coordinate split, no-overwrite behavior, cancellation of an external process and all 17 effect toggles changing samples. MP3/WAV/FLAC are decoded and measured for duration. Measurements are not listening tests.
- Offscreen desktop script sends a drop event for three MP3s, drags and trims, sets backing, syncs, splits, duplicates, deletes, undoes/redoes, clicks Radio, reads recovery, saves and reopens, starts and seeks dummy playback, exports a two-second WAV through the UI code and detects missing media. File dialogs are intercepted. This is not interactive desktop validation.
- One full script run took 9.025 s wall, 6.111 s user, 2.513 s system. Desktop process peak RSS 70,804 KiB excluding child processes. These are test workload observations, not sustained playback benchmarks.
- Two consecutive builds matched. An isolated user namespace dpkg installation and removal with a temporary root passed with dependency checks bypassed because that database was empty. The installed Python entry point remained running for a two-second offscreen smoke check using host dependencies. Clean apt resolution, desktop menu launch and CI execution remain unverified.

## Known limits and release gates

No listening, real sound device, X11/Wayland, power, long-session, live desktop or named song acceptance pass. Test fixtures are synthetic and ephemeral. Tempo assumes a steady 4/4 pulse, roughly 70–194 BPM automatic range. Score is normalized autocorrelation, not calibrated probability. Manual key and tempo corrections are clip-specific. No variable tempo maps or reliable downbeat detection. Reverse on long media can use significant memory. The playhead uses elapsed time, not audio device feedback. Seeking can decode preceding material. Effects and mix changes require restarting playback. Loop restart is not gapless. Timeline zoom and horizontal scrolling can move the ruler or headers out of view. Recommended width 1366 or more.

Demucs integration is experimental. No PyTorch/model was installed. Real separation, progress during inference, cancellation of that specific backend, output quality, cache reuse and licensing of a distributable checkpoint remain unverified. No automatic model installer. No AppImage or standalone ELF release. No hosted GitHub repository, signing, remote CI result or distribution approval.

## Listening checklist

Use your own authorized local copies. Import three songs without pre-entering BPM. Check backing tempo and phase against audible hits near start and end. Set backing and confirm rate is invariant. Separate the second source, mute its original and add the third vocal. Check alignment at three points, tune and cut vocals, compare effect bypass, save and reopen. Compare captured output against PCM export after latency compensation. Check lossy peaks, stereo balance, dropouts, clipping, laptop CPU/RSS, seek latency, real crash recovery and install/remove on clean Debian under both display servers. Do not promote to stable until these pass.

## Alpha 2 acceptance evidence

The Alpha 1 notes above are historical. The tagged Alpha 2 build adds the features documented in docs/MEDIA.md. Original 10 tests and desktop workflow passed before development. Full rerun passed 17 unit/integration tests with no skips plus the editor and media manager offscreen scripts. The verified wheel was downloaded and installed in a temporary user profile using the setup backend. The actual GUI confirmation was not clicked. Repeat the network-independent suite with scripts/check.sh. For all tests set FUSION_TEST_WHEEL to the absolute path of the verified wheel before running scripts/check.sh. Without it two loopback cases and the optional manager network branch are skipped.

Tested on Debian 13 with synthetic sources only. A loopback HTTP server exercised real yt-dlp metadata and transfer, 404, truncated response, duplicate queue suppression, immediate cancellation and library import. A 120 BPM impulse signal was detected after downloading without altering existing timeline clip count. Explicit backing selection worked. Tested retry after a simulated conversion failure, simulated low space, malformed URL rejection, hostile title sanitization, absent downloader and missing Demucs diagnostics. Converted three-second video with tone to all nine formats, confirmed audio duration and video stream presence, bounded MP3 trim and sample rate, silence removal and collision preservation. Playback remained active with dummy audio during conversion. Shared subprocess cancellation was tested independently. No external platform, real device, thumbnail rendering, post-download Demucs inference, physical disk exhaustion or perceptual quality certification. Two-worker throughput and platform-specific extractors need further testing.

## Desktop and playback upgrade

The [upgrade audit](docs/UPGRADE.md) supersedes the Alpha 1 transport, waveform, layout and test observations for current development builds. This is an evaluation build. Verify on a real low-memory laptop and against annotated, authorized recordings before promotion.

## Desktop workflow additions

Sample Mode stores one source repeat and an optional phase. Clip Length extends the timeline without duplicating sources or decoders. Gain keyframes store normalized positions and linear amplitude. FFmpeg evaluates their envelope in 256-sample blocks. Split and trim remap the envelope and keep sample phase. Source repeat memory is bounded to 30 seconds of PCM per clip. Long effect-heavy seeks may still need preroll. Sample Mode and automation keys require the current editor to render accurately.

The streamlined toolbar groups Edit and Mix controls while preserving the timeline height and splitters. The public DJ.Studio [sample handles](https://help.dj.studio/en/articles/8558662-samples) and [automation docs](https://help.dj.studio/en/articles/8213331-automation-editor-and-effect-blocks) informed the workflow. No binaries were decompiled.

Debian 13 offscreen regression passed 22 tests with two optional remote-downloader cases skipped, and all three UI workflows. The matched Eco benchmark measured 154.7 MB process-tree RSS, 2.82% of one CPU and zero queue starvation in the five-second two-deck window. Warm startup was 249 ms, idle RSS 114.1 MB and idle CPU had no measured ticks. These are dummy-output measurements on the existing reference host. Dedicated Surface Pro 7 touchscreen, battery, sound and 4 GB testing remains open.

The managed installer was exercised in a temporary profile. A CPU inference smoke test with the verified model and SoundFile WAV backend produced four three-second, 44.1 kHz stems from a synthetic tone. Fast took 7.01 seconds on the reference host and the largest child peaked at 1,066,624 KiB RSS. This validates output and confirms why separation remains opt-in. It does not grade musical isolation quality or long-song memory on a 4 GB Surface.

The [1280×720 sample and keyframe capture](docs/bench/sample-mode.png) shows the clip after extending a short repeat. Removal was exercised against both real optional installations. Source audio and all five rendered outputs remained on disk. Restart recovery was checked through the Qt entry point with the quit call intercepted.

## Automix and rendered level review

Verified from merged baseline aa7147b. A draft locks the opening library row, then chooses library order or a deterministic greedy ranking using key compatibility and adjacent tempo. A single target BPM constrains all clip rates to 0.85–1.18×. Short clips, weak pulse scores and large stretches are rejected. Step size and offset use the existing constant beat grid. It does not detect phrases, energy curves, breakdowns or variable tempo. Append starts at the end of the project and leaves existing clips and fades untouched. Existing project tempo stays in place when appending, so the ruler can differ from the appended draft's beat grid. The [review capture](docs/bench/automix-review.png) uses synthetic fixture names.

Mix level review measures integrated loudness and true peak after the limiter and before encoding, with a −1 dBTP advisory. It renders without creating a media file. Encoders may change peak levels. The transport now finishes queued audio when a live edit leaves no audio after the queue, and buffers partial PCM frames until they are complete.

The matched Eco synthetic benchmark on Debian 13 measured the following whole process tree. These are single runs with dummy output, not statistically significant changes or Surface Pro 7 measurements.

| Metric | Baseline | Candidate |
|---|---:|---:|
| Warm startup | 270 ms | 222 ms |
| Idle RSS | 114.1 MB | 114.2 MB |
| Playback RSS | 154.0 MB | 153.6 MB |
| Playback CPU, one core | 2.82% | 3.42% |
| Queue starvation | 0 | 0 |

Local baseline ran 22 tests with two optional network skips and three offscreen workflows. Candidate ran 26 with two optional network skips and four workflows. Audio measurements use generated fixtures. Real-recording phrase accuracy, long continuous overlapping mixes and hardware dropouts remain open.

### Surface Pro 7 acceptance

On Debian 13 with Eco on, import three authorized tracks with known BPM, review an Automix draft, audition before and after a seek, and undo the draft once. Play on the built-in output and headphones and listen for pops across a transition during library activity. Run Check mix levels, export WAV, and compare timing by ear. Repeat with a longer set on battery and note available RAM, output backend, and any stalls.

## Native workspace candidate

See the 1280×720 [before](docs/bench/workspace-before.png), [after](docs/bench/workspace-after.png), and [Hold envelope](docs/bench/workspace-hold.png) captures. Qt offscreen checks cover the old project format, color save and reload, shortcut conflicts and typing, layout fallbacks and persistence, and numeric Hold editing. A second offscreen run used QT_SCALE_FACTOR=2. The Surface touchscreen, OS shortcut collisions, and a real screen reader still need testing. The font preference changes text size; Qt and the desktop control display scaling. Help remains accessible from the existing menus.

For the visible timeline profile, run `QT_QPA_PLATFORM=offscreen PYTHONPATH=. /usr/bin/python3 scripts/bench_timeline.py`. It measures 30 warm repaint calls on a 1280×720 viewport with 200 synthetic 20-second clips at quarter-pixel-per-second zoom. Median synchronous repaint was 223.5 ms at 052d8cc and 34.6 ms after reducing subpixel beat marks. No playback or export data is downsampled by this change.

The matching short Eco playback probe returned 422 → 361 ms startup, 114.0 → 115.0 MB idle RSS, 153.4 → 154.2 MB playback RSS, and 7.82% → 6.70% of one core. Both samples had no observed queue starvation and no idle CPU ticks. The measurements use SDL dummy output and include the complete app process tree. These single runs do not establish sustained throughput or battery changes.

The optional clip color and gain mode fields preserve existing projects. Linear stays the default. Hold is evaluated in the shared FFmpeg graph and retains its values across a clip split. Nonlinear envelopes, dedicated automation lanes, ripple editing and timeline markers are future work. Avoid adding them until the simpler controls have been tested in actual sessions.
