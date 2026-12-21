# Alpha 7 candidate

Built on Alpha 6 GitHub commit `8ecc31f`. Main remains on Alpha 6 until approval.

## Audit and changes

| Confirmed in Alpha 6 | Candidate behavior |
|---|---|
| Battery Saver drew one cursor update per five 30 ms pumps | Cursor updates every pump; meter and clock independently throttled |
| Eco checkbox could leave the timer out of sync | One profile setter updates the timer, checkbox, Settings and persistence |
| Settings had five sparse tabs | One scrollable grouped page, with two columns where they fit |
| Only Visualizer navigation respected enablement | The registry gates the optional rail entries and relevant File actions |
| Addon installation shared the Media window | Separate searchable Addon Manager, using the existing verified installer and job queue |
| Saved splitter geometry was accepted without validation | Restore validates and clamps widths; Settings can reset layouts |
| Manual alignment always showed the start of the overlap | Center and span controls navigate the clip pair; the audition uses the displayed range |
| Four visualizer styles and overlays are preview-only | The preview/export boundary is labeled explicitly |

Battery Saver continues to cap Manager workers at one. The SDL queue capacity, FFmpeg threads, live-edit debounce, source audio and atomic recovery writes were left in place. Correlating those with audible responsiveness needs an audio-device and input trace. The candidate has no measured battery-savings claim.

## Smart Sync

Enable Smart Sync from Extensions. Select a backing clip and use Analyze only, Synchronize selected or Synchronize project. Review the local-tempo notes and check each proposed correction before applying. The backing clip is preserved. Changes are one undoable project edit. Silence, uncertain pulse, suspected variable tempo and large stretches are left for manual review. Offset estimation still uses the existing source beat anchor. AAC/MP3/WAV source files are never rewritten.

Smart Sync reuses cached analysis envelopes and the NumPy rhythm estimator. Its 12-second estimates can flag some tempo drift, but are not a full beat map. Local estimates are recomputed per review. No worker decodes audio twice for Smart Sync. A mixed stereo file can be inspected in the context of another reference, but stretching that file cannot independently realign its component layers.

The [librosa dynamic-beat example](https://librosa.org/doc/0.11.0/auto_examples/plot_dynamic_beat.html) is a candidate for offline comparison. The [Mixxx manual](https://manual.mixxx.org/2.7/en/chapters/preferences/beat_detection) distinguishes constant BPM from variable beat grids. [Rubber Band](https://breakfastquay.com/rubberband/code-doc/classRubberBand_1_1RubberBandStretcher.html) documents key-frame time maps for offline stretching. The candidate adds none of these as dependencies and makes no accuracy, CPU, licensing or disk-space comparison against alternative engines.

## Validation and limitations

Baseline and candidate run `scripts/check.sh`. Smart Sync fixtures cover steady pulse, half-time interpretation, variable tempo flagging and silence. Offscreen workspace tests cover profile consistency, optional navigation, legacy preference behavior and 125% Qt scaling.

Three matched two-second windows with generated audio, Qt offscreen and SDL dummy output measured 6.5–7 Hz before and 33–33.5 Hz after. This counts narrow playhead-strip update requests, not compositor-presented frames. Both builds recorded zero queue underruns in these windows. Reproduce with `experiments/bench_playhead.py` in both checkouts. The first two-track desktop probe measured 0.241 → 0.431 s startup and 157.3 → 158.3 MB playback process-tree RSS. Those single-run readings were collected during development alongside checks and cannot establish a startup or CPU regression. Surface power, thermal and touch behavior remain unverified.

Still pending: variable-tempo warp maps and audition, phrase and downbeat recognition, full visualizer export parity, robust positions across multiple displays, broader compact and high-DPI testing, shared background CPU scheduling, audible latency and sustained physical benchmarks. Smart Sync adds reviewable constant-tempo correction. It is not a finished automatic warp engine.
