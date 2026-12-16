# Alpha 4 performance candidate

Baseline is Alpha 3, commit `724c900986edf845b5d0b8499c73ffb99baac897`.

## Surface evidence

One earlier five-minute battery Eco recording had roughly 15.18 W mean whole-device draw, a 92°C sensor sample, a worker CPU peak of 218% of one logical core, a 141.9 ms maximum scroll delay, and one underrun. The available throttle counters did not increase. This recording cannot establish whether those events had a common cause. There is no matched charger recording.

During a new recording, `performance.json` aligns one-second UI summaries, hardware samples, and generic worker job start/end markers to elapsed seconds. Battery discharge Wh uses the reported discharge rate over intervals bounded by valid discharge readings. The report includes coverage, pack energy readings when available, and Intel RAPL package energy when readable. RAPL covers CPU packages and is a separate measurement from device-wide discharge. Unavailable values are null.

## Development workspace measurements

Debian 13 x86-64, FFmpeg 7, offscreen Qt and SDL dummy audio. No Surface battery, RAPL counter, or physical sound device was available. Four repeated renders for each setting used the same generated 11-second stereo fixture with overlapping input, effects, and pitch-preserving stretch. The columns are wall time and aggregate FFmpeg CPU time in seconds, both medians.

| Tracks | Decoder / filter threads | Wall s | CPU s |
|---:|---|---:|---:|
| 2 | Auto / 2 | 0.617 | 0.634 |
| 2 | 1 / 1 | 0.578 | 0.611 |
| 2 | 2 / 2 | 0.676 | 0.618 |
| 8 | Auto / 2 | 2.190 | 2.067 |
| 8 | 1 / 1 | 1.967 | 2.054 |
| 8 | 2 / 2 | 2.066 | 1.922 |

The eight-track CPU result repeated at 2.068 s versus 1.927 s (6.8% lower). The two-track repeat favored automatic decoding. All combinations produced identical PCM hashes. Eco preview caps decoders at two threads for the measured larger workload. Offline export and Beat Lab retain their settings. This CPU result does not measure energy saved.

Short offscreen timeline tests (three six-second runs per configuration) recorded no underruns. Median per-run paint p95 was 2.14 → 3.00 ms at two tracks and 4.58 → 5.42 ms at eight tracks. CPU sampled during the steady part was 4.32% → 4.65% and 4.65% → 5.64% of one logical CPU, respectively. The samples omit initial render work and include diagnostics on both builds. Peak summed RSS stayed near 100 MiB. The decoder-only improvement did not translate to a verified end-to-end improvement in these runs. Hold promotion pending further comparison.

A PCM freeze experiment took 2.641 s to write and 0.148 s median to replay, with the same PCM hash. A reusable freeze would need reliable invalidation for edits and missing media and a disk budget. The experiment does not ship a freeze command. Short queue and pump trials use SDL dummy output, which cannot measure PipeWire buffering or device latency. The existing audio backend and production buffer defaults remain in place.

Eco serializes song analysis and defers explicit re-analysis requested during timeline playback. Automatic battery Eco is optional and leaves system power settings alone.

```sh
PYTHONPATH=. /usr/bin/python3 experiments/bench_preview_threads.py
QT_QPA_PLATFORM=offscreen SDL_AUDIODRIVER=dummy PYTHONPATH=. /usr/bin/python3 experiments/bench_eco_playback.py 8
QT_QPA_PLATFORM=offscreen SDL_AUDIODRIVER=dummy PYTHONPATH=. /usr/bin/python3 experiments/bench_eco_playback.py 8 150 20
```

## Surface protocol

Use the same media, timeline, zoom, preview settings, output device, brightness and display scaling. Repeat each run at least three times, alternating builds on each power source. Record at least five minutes per run. For longer workloads, take consecutive recordings and keep playback running between captures. Compare fixed-duration energy separately from energy to finish analysis or separation. For per-frame and underrun measurements use Settings → Diagnostics in the app. The terminal can record system and process counters separately.

```sh
python3 scripts/diagnostics.py --duration 300 --scenario 'Battery timeline editing' --output battery-edit.zip
python3 scripts/diagnostics.py --duration 300 --scenario 'Charger timeline editing' --output charger-edit.zip
python3 scripts/diagnostics.py --compare battery-edit.zip charger-edit.zip
```

Repeat with idle, two and eight tracks, playback while editing, Beat Lab pad performance, background analysis and optional stem separation. For freeze feasibility, compare repeated playback of the same rendered PCM and unfrozen mix, including the one-time render cost. For processing tasks, start recording before starting the job and stop when it completes. Record the same warm or cold cache condition for both builds. Capture temperature, throttle-counter changes, CPU frequency, process usage, frame-time percentiles and underruns alongside energy. No physical battery savings, sustained thermal improvement or real device latency has been verified.
