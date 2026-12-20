# Alpha 11 candidate — Album Studio

This candidate expands the existing Album Maker into a local album workspace while retaining its arrangement-section export path.

## Delivered

- Import audio files and media paths referenced by `.fusion` projects; scan metadata in shared background jobs.
- Reorderable album tracks, individual and bulk tag editing, missing-media relinking, and saved/reopened `.falbum` manifests with project-owned artwork.
- JPEG/PNG validation, drag-to-crop, bounded 1400-pixel artwork sizing, Mutagen metadata and cover embedding for MP3, FLAC, MP4/M4A, Ogg/Opus, WAV and AIFF.
- Copy-first exports preserve source files. Metadata verification reopens every exported audio file. Artwork bytes are extracted and SHA-256 checked when embedded.
- Separate tracks, gapless continuous master, optional crossfades and `loudnorm` master, M3U8, limited WAV/MP3 CUE and portable folder/ZIP exports.
- Mutagen is an explicit Debian dependency (`python3-mutagen`); its GPL-2.0-or-later license and project source are listed in third-party notices.

## Validation performed in the workspace

- `scripts/check.sh`: 69 tests passed, 2 skipped; all included offscreen integration scripts passed.
- New Album Studio tests cover portable Fusion project media resolution and traversal rejection, saved project/art round-trip, missing media, duplicate rejection, copy cancellation, M3U8/CUE/ZIP generation, continuous/gapless and crossfaded normalized output, embedded-art verification, and decoded audio equality for MP3, FLAC, M4A, Ogg, Opus, WAV and AIFF metadata-only changes.
- The album dialog smoke script passed offscreen. The Alpha 11 Debian package was built, inspected and extracted; the extracted application remained open for the timed offscreen smoke check.
- These are workspace/automated checks, not physical Surface battery, touchscreen, or acoustic listening tests. Quod Libet and VLC executables were not installed in this workspace, so GUI playback in those players remains unverified. Format-level tag extraction and stream decoding were tested with Mutagen and FFmpeg.

## Known limits

- A `.falbum` manifest references original audio paths; the portable export folder/ZIP collects copies. If source files move, reopen the manifest, use **Relink selected…**, then save.
- Crossfade and loudness normalization apply only to the rendered continuous master. They require a new audio render; separate tagged copies are not re-encoded.
- Album loudness target is a fixed −14 LUFS / −1 dBTP starting point. Review the render for the intended playback context.
- CUE generation is limited to WAV/MP3 and individual-file index zero. Player support varies.
- Some players do not display all embedded cover-art types. A cover image is also saved in the album export folder.
- The original arrangement-range renderer still uses seconds-based range editing.

## Candidate artifact

`fusion-studio_0.1.0-alpha11_amd64.deb` is a local candidate and has not been published or pushed to `main`.
