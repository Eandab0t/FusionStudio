# Night Bus Signal

A ninety-second original mix built with editable Fusion Studio clips, a Beat Lab pattern, separate synthesized instrumentals and speech, and Fusion Studio's offline render graph. The supplied DJ.Studio reference is absent from the generator and demo assets.

## Reproduce

On the benchmark checkout, run with Debian FFmpeg providing Rubber Band, libflite and LAME.

    PYTHONPATH=. /usr/bin/python3 scripts/production_demo.py /tmp/night-bus-new

Choose a fresh directory. The script renders twice to check byte-identical WAV output, reopens the portable project, and verifies render-graph equality. Keep Sources beside the project when moving it. The vocal is original scripted synthetic speech and the project does not require Demucs or network access.

| Section | Timeline | Main edit |
|---|---:|---|
| Departure | 0–37.5 s | Low-pass opens into the first arrangement |
| Night junction | 30–67.5 s | 122 to 128 BPM with locked pitch |
| Last stop | 60–90 s | New voicing and Beat Lab fills, filter and gain fade |

Each overlap spans 16 beats. Vocals and fills are separate editable clips. Radio-filtered source slices create vocal chops. All three instrumentals share A minor, and the analyzed tempo and first-beat offset matched their authored grids on these fixtures.

The opt-in 5 ms fades soften hard clip edges. The editable low-pass envelope blends dry signal with a 900 Hz low-pass path. Export uses channel-linked Rubber Band, higher-quality pitch shifting, and additional limiter headroom. Preview retains the existing lighter settings. Samples are trimmed on explicit frame boundaries. Stateful processing still needs preroll on complex seeks.

Human listening is pending. Compare the demo at matched loudness to the reference, particularly 0:28–0:39 and 0:58–1:09. Check speech against the instrumental and the fade through 1:30. Physical audio playback, natural vocal separation and Surface Pro 7 thermal and battery behavior were not validated.
