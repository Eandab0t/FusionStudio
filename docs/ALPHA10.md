# Alpha 10 candidate — Album Maker and concurrent work

## Included

- **Mix → Album Maker** and **File → Album Maker** define ordered sections from selected clips or manually entered arrangement times. Sections render the audible arrangement, retaining layered lanes and the existing effects, automation, fades, and mix graph.
- Export separate ordered WAV, MP3, or FLAC tracks with title, artist, album, and track-number tags where supported; optionally create one continuous master by joining sections in the displayed order. Existing output files are protected.
- Album renders run in the background and can be cancelled. Timeline edits and playback remain available while rendering.
- Editor jobs now have independent cancellation and completion state. Editor and Media Manager jobs share a two-slot CPU processing budget; Eco reduces it to one. Qt applies job results and project mutations on the UI thread. Project replacement and restart still wait for active editor jobs.

## Verification

- `sh scripts/check.sh`: **59 tests passed, 2 skipped**. The skips require a verified local yt-dlp installation. All 13 included offscreen desktop/integration scripts passed, including the actual export dialog, Beat Lab, media manager, compact workspaces, Album Maker controls, and concurrent job cancellation/editing.
- Album rendering used generated sine-wave fixtures. WAV track and continuous-master durations, FLAC continuous-only output at 48 kHz, MP3 track metadata, safe existing-file handling, invalid ranges, and section ordering passed FFprobe/unit checks.
- Debian package `0.1.0~alpha10` built. Its extracted Python application entry point remained open for a three-second offscreen smoke launch and included both Album Maker modules.
- `git diff --check` passed.

These checks ran in an offscreen development environment with synthetic audio. They do not establish physical playback latency, sustained Surface Pro 7 battery savings, thermals, or absence of underruns during heavy concurrent work.

## Limits

Track boundaries are entered in seconds. There is no saved album-plan file, cover-art editor, disc layout, CD gap protocol, or silence detection. The continuous master concatenates the ordered ranges without adding gaps. Large renders can compete with playback; Eco caps background processing at one slot but has not been measured on the target Surface. If a later section fails, the current implementation removes files created by that album operation where possible; no automatic rollback can undo external changes to the output folder.
