# Smart Sync: Song Sync mode

Smart Sync is the existing optional extension. Enable it from the Extensions hub. Song Sync adds separate Beat Sync and Pitch Sync proposals to its review dialog. Choose a reference clip, then analyze the selected clips or all project clips. The reference is never included in the proposed changes. Check each row you want to apply; one Apply action is a single undoable project edit. Source files remain untouched.

## Beat and pitch proposals

- Beat Sync compares cached waveform pulse estimates in overlapping 12-second windows across the target clip. It interprets half/double time, checks for a steady reference and target, estimates beat phase, and proposes a constant stretch plus nearest-beat, four-beat, or four-bar grid alignment.
- Pitch Sync can propose exact tonic/mode matching or the closest compatible Camelot key. It treats tempo-derived pitch as part of the current sound, keeps pitch independent after applying a correction, and limits automatic key shifts to three semitones. Major/minor mismatch, unknown keys, or larger shifts require manual review.
- Combined mode proposes both changes. The proposal reports original and target tempo, stretch ratio, timing offset, key/pitch change, pulse confidence, and a key-profile separation heuristic when the analysis cache contains one. That key heuristic is not a calibrated probability; old cached analyses report it as unavailable.
- **Audition before / after** opens the existing Beat Alignment waveform and preview. Toggle Show original timing to compare the source arrangement with the proposed correction. Applying from that dialog remains undoable; closing it without applying leaves the project unchanged.

## Limits

The current analyzer is a constant-tempo estimator, not a complete beat tracker. Its local windows can flag likely drift and weak pulse, but flagged material is not automatically warped. The four-beat and four-bar choices align the existing first-beat anchor and assume the source downbeat; they do not recognize musical phrases or detect downbeats. Add/check a beat grid manually for those songs. A single mixed stereo file cannot have its component layers synchronized separately.

The renderer uses the existing FFmpeg Rubber Band filter for independent tempo and pitch. The installed filter exposes tempo, pitch, and formant options, but formant preservation is not currently a Song Sync control. No new audio engine or processing dependency is added. Stretch and pitch suggestions are estimates and should be auditioned, especially for vocals and large changes.

Beat Alignment now stores an optional per-clip beat map as ordered source-time / musical-beat anchors with confidence values. Legacy clips continue to use BPM and first-beat offset; a linear map is derived for display and is only persisted when edited. In Beat Alignment, edit anchor rows, add an anchor at the view center, set the selected anchor to beat zero, or remove an anchor (at least two must remain). These edits are saved through the normal undoable clip edit and survive project save/reopen. The comparison view draws the map on the source waveform, and the dialog reports offsets at shared beats. The map is currently editorial metadata and grid visualization: preview and export still use the existing constant-tempo renderer. Variable-tempo warp, automatic phrase detection, and full-song rendered alignment are not implemented or validated yet.

## Validation

`tests/test_smart_sync.py` covers steady and half-time BPM matching, silence, drift flagging, pitch-only and combined proposals, mode mismatches, and bounded shifts. `tests/test_smart_sync_ui.py` exercises selected-clip analysis, before/after proposal review, applying a checked row, preservation of the reference clip, and beat-map editing. `tests/test_beatmap.py` covers legacy-grid mapping, piecewise interpolation/inversion, validation and project round-trip.
