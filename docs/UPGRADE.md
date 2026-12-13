# Desktop and playback audit

Private review branch based on main 90ef285. The pre-edit checkout matched all 26 GitHub blob hashes. Original code used PyQt5, NumPy, FFmpeg/FFprobe and an FFplay playback subprocess. The original tests passed with 15 executed and two optional downloader tests skipped, plus both offscreen scripts. See STATUS.md for earlier milestones. The table compares public documentation against code and the checks identified below. It is not a user study or a hands-on evaluation of the proprietary application.

## Workflow evidence

| Area | DJ.Studio documentation | Fusion Studio evidence | Remaining difference |
|---|---|---|---|
| Library and editing | [Navigation](https://help.dj.studio/en/articles/8105736-navigation-bar) and [Studio view](https://help.dj.studio/en/articles/8106005-studio-view-editing-arranging-controls) separate library management and timeline editing | Native menus, splitters, searchable collapsible library and pinned timeline strips. See captures and tests/transport_ui.py. | No separate full-window library mode. |
| Independent layers | [Samples](https://help.dj.studio/en/articles/8558662-samples) layer additional material over a mix | 16 lanes, drag, trim, split, undo, recovery. tests/desktop.py and tests/test_engine.py | No advanced region grouping. |
| Timing | [Studio view](https://help.dj.studio/en/articles/8106005-studio-view-editing-arranging-controls) includes downbeat and individual beat repair | Source tempo, tap, half/double, anchor under cursor, beat/bar alignment. Generated 100 and 120 BPM fixtures. | One constant grid per clip. No irregular beat maps or verified real-track detection rate. |
| Harmony | [Harmonic matches](https://help.dj.studio/en/articles/8118455-harmonic-matches-explained) use Camelot relationships | Major/minor codes, manual key and tonic matching. tests/test_mix.py verifies 24 distinct codes, known mappings and single-tone abstention. | No adjacent-track score. Chroma templates are estimates. |
| Ordering | [Harmonize](https://help.dj.studio/en/articles/7878402-harmonize-previously-automix) can order and blend tracks | Placement is explicit, including pair transitions. | Automatic ordering deferred. |
| Crossfades | [Transition editor](https://help.dj.studio/en/articles/8106059-transition-editor) provides timing and presets | Ctrl-select a pair, choose beats, preview rate and actual overlap, apply or audition. Tested aligned pulses, constant summed power and undo. | One equal-power shape. No stem or EQ transition templates. |
| Automation | [Automation editor](https://help.dj.studio/en/articles/8213331-automation-editor-and-effect-blocks) supports time-varying filters and volume | Clip effects, gain, fades and qsin crossfades. FFmpeg samples measured in tests/test_engine.py and tests/test_mix.py. | No editable EQ, gain or filter point curves. |
| Output | [Export](https://help.dj.studio/en/articles/8106079-exporting-mixes) includes audio and project destinations | MP3/WAV/FLAC, solo and ranges. Shared graph. Tests decode all three and check durations. | No DAW session or video mix export. |
| Stems | [Mashup tutorial](https://dj.studio/academy/making-mashups) extracts parts to lanes | Existing opt-in local worker and media integration retained. Missing dependency test only. | No validated weights or inference claim. |

## Engineering decisions

- The 40 ms idle timer updated labels even in a stopped session. Playback now owns a 20 ms pump and the timer stops on pause or stop. The normal display refreshes every other tick and Eco every fifth. Repaint invalidation follows the old and new cursor strips. Cached geometry holds at most 128 tiles of 256 pixels. Analysis disk eviction uses a 128 MiB budget for hash-named JSON only. Active and undo-referenced media remain in RAM. Recovery, optional models and stems are never eviction targets.
- Qt 5 Multimedia imported on the test host but QAudioDeviceInfo.defaultOutputDevice().isNull() returned true. No Qt audio plugin directory was present. Adding another backend solely for this host would expand the dependency set. Instead use the [SDL2 queue](https://wiki.libsdl.org/SDL2/SDL_GetQueuedAudioSize) already used by Debian FFplay and available locally. libsdl2-2.0-0 is now an explicit Debian dependency. No new library installation was required on this reference machine. The Python binding uses standard ctypes and the SDL2 ABI on Linux amd64. FFplay remains a baseline diagnostic only.
- A single nonblocking FFmpeg stdout pipe supplies signed 16-bit stereo at 44.1 kHz. Position uses submitted minus queued bytes. This tracks device submission, not exact acoustic output. The 250 ms device queue caps at 44,100 bytes. Short loops retain at most 5,292,000 additional bytes. The meter reads the larger absolute channel sample at enqueue time, not true peak or loudness. SDL device initialization is synchronous. Stopped producers are reaped outside Qt. There is no claim of hard realtime scheduling.
- Unprocessed unity-rate seeks use input-side seeking. Time stretch and stateful effects retain preroll. Normal edits coalesce over 90 ms (180 ms Eco), replace the producer at the next unsent frame and preserve queued audio. A slow graph can still drain the queue. Loops, library previews and bounded auditions use a snapshot. Loops over 30 seconds restart. Very short loops and device failures need hardware testing.
- After eight clips, preview starts a new graph at the next non-overlapping boundary. A continuous overlap chain can exceed eight inputs. Offline export keeps the full graph. The [FFmpeg filters](https://ffmpeg.org/ffmpeg-filters.html) and Rubber Band provide mixing, qsin fades, time and pitch. No hand-coded stretcher or second DSP path. Preview window boundaries can reset limiter history. Exact sample parity at these cuts is unverified.
- Transitions align incoming beat phase and tempo to the first clip, keeping the designated backing fixed. The incoming clip gets a fixed rate and pitch lock. Fades live on the clips as optional mix_in and mix_out seconds. Moving, trimming or resyncing clips later does not maintain a linked transition. Reapply when needed. Avoid stacking a manual fade over the same edge.
- Removed unused imports and dormant manager fields. No feature removed. Media queue concurrency drops to one in Eco. Editor analysis and optional Demucs are separate, so this is not a global CPU quota. See RESEARCH.md for aubio, librosa, Essentia, KeyFinder, Signalsmith and SoundTouch comparisons. Do not adopt another analyzer until licensed recordings with reviewed annotations show a measurable benefit.

## Reproduction

Use a clean working tree and Debian 13 runtime. Run scripts/check.sh. Set FUSION_TEST_WHEEL to an absolute path to the verified optional wheel for local HTTP tests. Run PYTHONPATH=. /usr/bin/python3 scripts/bench.py /tmp/fusion-run and repeat with FUSION_ECO=1. For comparison, invoke the same final script by absolute path with PYTHONPATH set to a clean 90ef285 checkout. Use no Eco flag on the old code. Read the JSON and screenshots in each output directory.

## Development skill

The canonical file is skills/fusion-studio-development/SKILL.md. For Codex, reference that file directly or link its directory under .agents/skills/fusion-studio-development and invoke $fusion-studio-development. For Claude Code, reference the file explicitly or link its directory under .claude/skills/fusion-studio-development and invoke /fusion-studio-development. From the repository root, choose the appropriate pair below. Existing paths are left intact.

```sh
mkdir -p .agents/skills
ln -sT ../../skills/fusion-studio-development .agents/skills/fusion-studio-development
```

```sh
mkdir -p .claude/skills
ln -sT ../../skills/fusion-studio-development .claude/skills/fusion-studio-development
```

Restart the client if needed. No agent is required by Fusion Studio. See [Codex skills](https://developers.openai.com/codex/skills/) and [Claude Code skills](https://code.claude.com/docs/en/skills).

## Measurements · Debian 13 amd64

Reference workspace reported AMD EPYC 9V74, nine available CPUs, 10,206,448 KiB RAM, Python 3.13.5, Qt 5.15.15 and FFmpeg 7.1.6. No GPU or device access needed. Offscreen Qt, dummy SDL, same two generated 24 s WAV measurement signals offset by six seconds. One warm run per configuration. Timings are observations subject to host scheduling, not distributions. Script parent samples Linux /proc every 50 ms by parent PID. Sum RSS across the full app process tree in decimal MB including shared pages more than once. CPU includes user and system ticks and reaped children, with one logical CPU equal to 100%. The monitor is outside the app. Idle uses a four-second Qt event loop. Playback sampling covers five seconds starting 500 ms after Play. Peak is the largest sampled value in that window, not an install or startup peak.

| Metric | [Before](bench/before.json) | [After](bench/after.json) | [Eco](bench/eco.json) |
|---|---:|---:|---:|
| Warm process start to shown, seconds | 0.326 | 0.220 | 0.182 |
| Idle RSS, MB | 112.9 | 114.0 | 113.9 |
| Idle CPU, % | 1.00 | 0.00 | 0.00 |
| Playback processes | 3 | 2 | 2 |
| Playback RSS, MB | 184.9 | 153.7 | 153.9 |
| Playback CPU, % | 11.13 | 7.26 | 3.82 |
| Median of five synchronous seek handler calls, ms | 15.89 | 1.46 | 1.71 |
| Observed empty queue events | unavailable | 0 | 0 |

Idle zero means no measured CPU tick during that short window. Seek handler latency excludes decode, device buffering and speaker output. Dummy output cannot establish acoustic dropout rates. Standard and Eco met the provisional numeric limits in this workload. A 4 GB laptop, physical audio devices and sustained heat were not tested.

### Captures

[1280×720 before](bench/before.png) · [1280×720 after](bench/after.png) · [1366×768 before](bench/before-1366.png) · [1366×768 after](bench/after-1366.png)

Same offscreen window geometry, sources and playhead. The old view used two full rows of controls and a fixed inspector. The new one places infrequent commands in menus, keeps transport and output level together, and makes the library and inspector resizable. Vertical inspector scrolling remains necessary. The synthetic tones have no reliable musical mode, so the revised analyzer leaves the key unknown.

### Acceptance limits

Full local rerun with a verified optional downloader wheel passed 21 tests plus the baseline smoke and three offscreen desktop scripts. CI omits the optional wheel and its network cases. The hour test assembled 450 eight-second clips, saved, reopened, sought to 59:55 and rendered the final two seconds. It did not play or export a full hour. The test suite also checks missing media, recovery data reload, four seeks, editing while playing, an exact 250 ms loop buffer, constant summed power of separate fade envelopes, 16 overlapping inputs, authorized loopback download, conversion and all three export types. Recovery replay is not a power-failure test. No supplied, rights-cleared real recording with tempo and key annotations was available. Real-track accuracy, model inference, actual headphone listening, Wayland and X11 remain release gates.
