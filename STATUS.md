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
