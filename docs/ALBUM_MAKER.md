# Album Maker

Album Maker turns the current audible timeline into an ordered release. Open it from **Mix → Album Maker** or **File → Album Maker**.

## Build an album

1. Arrange and mix the songs in Studio. Select a clip and use **Add selected clip** to make a track range, or use **Add range** and set its in/out time. Each range is rendered from the full audible arrangement, so overlapping vocals, instrumental lanes, gain automation, effects, and transitions remain part of the album track.
2. Set the album title, artist, output folder, format, sample rate, and MP3 bitrate. Reorder ranges with **Move up** and **Move down**.
3. Choose **Export separate ordered tracks**, **Also render continuous master**, or both. The continuous master concatenates the listed ranges in their displayed order. When both outputs are selected, each range is rendered once to a temporary lossless WAV, then reused for the track encode and continuous master. Separate files receive title, artist, album, and track-number tags where the chosen FFmpeg muxer supports them.
4. Render runs as a cancellable background task. You can continue editing and playback while it renders. Album output uses the same offline FFmpeg graph as Studio export and never modifies source files or the project arrangement.

WAV and FLAC are lossless. MP3 is lossy. Choose an unused output name; existing files are protected. If a render is cancelled or fails, files already created by that album operation are removed where possible.

Current limits: track ranges are edited in seconds; there is no automatic silence detection, CD gap protocol, cover-art editor, disc layout, or saved album-plan file. The continuous master joins selected ranges in order, so the track list—not the original timeline gaps—defines its sequence. Transition audio is already included when it lies inside a selected range.

## Background work

Audio analysis, stems, exports, Beat Lab analysis, media downloads, and conversions run outside the UI thread. Independent tasks keep separate cancellation state and callbacks. A shared processing budget allows at most two CPU-heavy tasks at once, reduced to one in Eco/Battery Saver mode. Project replacement and application restart remain blocked while work is active to protect callbacks and project state. Playback and direct editing remain available.

Use **Cancel …** in the status area to cancel the most recently queued cancellable Fusion task. Media jobs have their own per-row controls. Task completion is delivered to the Qt UI thread; work that changes project data is applied there.
