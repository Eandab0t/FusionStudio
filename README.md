# Fusion Studio · 0.1 alpha 1

A local arrangement editor for Debian 13 amd64. Native Qt widgets, Python 3, NumPy and Debian FFmpeg. No login, external assistant or network needed to edit. GPL-3.0-only. This is an evaluation build. Keep backups. Use trusted local projects and media.

## Install

From the directory containing the download, run:

    sudo apt install ./fusion-studio_0.1.0-alpha1_amd64.deb
    fusion-studio

After installation use the desktop launcher. Debian packages supply the runtime. On Wayland install qtwayland5 if missing or use XWayland. FFplay uses SDL's system audio device. If silent, check the active output and application volume. Remove with sudo apt remove fusion-studio. User projects, optional models and cache are retained.

## First mix

1. Drag local MP3, WAV, FLAC or OGG audio onto the timeline, or use Import. Each song gets a lane until all 16 are occupied. Further imports may overlap on lane 16. Search and double-click library rows to reuse audio. Preview plays the original. Stop returns to zero.
2. Select the backing clip. Confirm Source BPM and First beat (seconds into the file). Check the estimated pulse by ear. Tap repeatedly, type BPM, or halve/double an octave error. Click Set backing. It adopts the clip's current rate and phase. A star identifies the protected clip. Sync all skips it. Changing master BPM retimes synced clips, leaving their starts fixed. Re-align if necessary.
3. Select another clip and press Sync. This sets speed to master BPM divided by its source BPM and aligns a beat. If an earlier beat would place the file before zero, it uses the next beat. Beat or Bar only changes placement. Use Free for fine timing or quarter beat, beat or bar snap for dragging. The initial beat is a pulse estimate, not a verified downbeat. Isolated vocals, live drummers and tempo changes need manual correction.
4. Optionally mark existing vocals or use Separate with a configured local installation. Mute the original lane by clicking its name. Separation works on the whole file. Align and sync new clips independently. The alpha does not inherit trims or effects.
5. Drag clip body to move or edges inward to trim. Ctrl-click to move several together. Seek on the ruler, then S to split. Split twice for regional effects. Use Duplicate for rendered repeats. Loop clip auditions that span of the mix with a restart gap.
6. Use Pitch st (0.01 semitone steps), Keep pitch and Speed. Match key offers a tonic shift for confirmation. Check mode and tuning manually. Quick Effects toggle in click order. Room uses short reflections. Level is dynamic leveling. Reverse buffers a clip in RAM. Echo tails stop at the clip boundary. Restart playback after edits. Click lane headers for name, solo, mute and level.
7. Space plays or pauses. Save a .fusion project. Export to a new WAV, FLAC or MP3. Solo lanes to isolate them. Set the time bounds for a section. Existing output files are refused. Use a Linux filesystem supporting hard links. Output uses stereo with a sample limiter. Allow extra gain margin for lossy encoding.
8. Ctrl+I/O/S import/open/save. Ctrl+Z/Y undo/redo. Ctrl+C/V copy/paste at playhead. Ctrl+D duplicate. Delete removes clips. Guide is available from the toolbar.

## Optional experimental stem integration

No model is bundled, fetched or silently installed. A missing setup produces a diagnostic. The adapter expects a trusted Demucs 4 CLI at ~/.local/share/fusion-studio/venv/bin/demucs and its local model repository at ~/.local/share/fusion-studio/models/ with htdemucs.yaml and matching signed-name .th files. See https://github.com/facebookresearch/demucs/tree/main/demucs/remote for the upstream layout. Only install weights you trust and are entitled to use. PyTorch checkpoints can execute code. No reference checkpoint was verified here. Code licensing does not establish model terms. The upstream is archived. Treat this as developer integration until real inference passes. Fast/Balanced/High request 0/1/3 shifts on CPU. No GPU or managed downloads yet.

## Files and recovery

Version 1 JSON contains version, bpm, master gain in dB, back (clip ID), files (absolute local paths), lanes (name/gain/mute/solo), and clips. Each clip has a unique id, path, zero-based lane, timeline start, source src and length in seconds, bpm, offset, key, speed ratio, pitch in semitones, lock, sync, gain, ordered fx names, optional fade seconds and vocal flag. No audio is embedded. Recovery after edits uses ~/.cache/fusion-studio/recovery.json. One editing instance at a time. A clean discard clears recovery. For missing files select the unavailable library row and Relink missing. Analysis cache keys use path, size and modification time. Analyze resets source corrections. Generated audio lives under ~/.cache/fusion-studio/stems and projects can reference it. Back it up before clearing any cache. Avoid sharing private paths or source media. Never use an untrusted project, executable, or model. No Mixtopia format compatibility.

## Development and packaging

    sudo scripts/deps.sh
    scripts/check.sh
    /usr/bin/python3 fusion.py
    scripts/build.sh

Run from the repository root. The package ships the readable Python source directly. Build twice and compare sha256sum on the same Debian toolchain. Do not publish without reviewing STATUS.md, licenses and the listening checklist. See docs/RESEARCH.md, THIRD_PARTY_NOTICES.md and .github/workflows/linux.yml.
