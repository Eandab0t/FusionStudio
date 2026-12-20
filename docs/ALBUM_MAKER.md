# Album Studio

Open **Mix → Album Maker** (also available from the File menu). Album Studio is the existing Album Maker workflow expanded with saved album projects and imported-media mastering. The original arrangement section renderer remains available from **Create from arrangement…**; it still renders the complete audible mix through Fusion Studio's existing offline graph.

## Build and reopen an album

1. Choose **New** or **Open…** for a `.falbum` project. Add audio using **Add audio…** or drag files onto the track list. **Import project media…** reads unique audio source paths from a `.fusion` project, including contained paths in portable projects; source audio is referenced rather than copied into the project.
2. Edit title, artist, album artist, genre, year, disc and track number in the table. Double-click cells for individual edits, or select several rows and choose **Bulk edit…**. Drag rows to set playback order. Select a JPEG or PNG cover and drag within the crop preview; the result is bounded to 1400 pixels and saved beside a `.falbum` project in its `.assets` directory.
3. **Save** or **Save As…** stores a versioned JSON manifest, album fields, track order, source references and a project-owned cover copy. Missing media is reported while opening. The `.falbum` file does not modify project files or originals.
4. Choose an export parent folder. Fusion Studio makes a named album folder, copies audio streams there, writes tags and artwork into those copies, then reopens the copies to verify title/album tags and supported embedded art. The original source file hash is not changed by metadata tagging.
5. Choose M3U8, optional CUE and/or ZIP output. **Continuous master** creates a WAV/FLAC/MP3 render by concatenating tracks in displayed order. Zero crossfade is a gapless concatenation; set a crossfade duration to blend adjacent songs. **Loudness normalize master** applies FFmpeg `loudnorm` only to the rendered master. It never changes the separate track copies.

Album tagging and rendering run in Fusion Studio's cancellable background job system, sharing its processing budget with other expensive tasks. A long copy/archive step or FFmpeg render does not run in the Qt event loop.

## Supported tagging and format limits

Mutagen supports common MP3, FLAC, MP4/M4A, Ogg Vorbis/Opus and WAV/AIFF ID3 metadata containers. The application embeds JPEG/PNG front covers for MP3, FLAC, MP4/M4A, Ogg/Opus and WAV/AIFF ID3 where the container handler supports it. Export verifies artwork by extracting and hashing the embedded bytes. Some players ignore otherwise valid embedded art for a given container; Quod Libet's own documentation calls its embedded-cover support incomplete for some formats. The exported `cover.jpg` or `cover.png` remains alongside the tracks as a fallback.

- MP3 metadata uses ID3; FLAC uses Vorbis comments and picture blocks; MP4/M4A uses the MP4 metadata atoms and `covr`; Ogg uses comments and a FLAC picture block.
- WAV and AIFF use ID3 chunks, which some players do not display. For broad compatibility, consider FLAC or MP3 when cover art must appear in every target player.
- Other Mutagen-readable formats may be importable but tag-writing is intentionally limited to the handlers above. Unsupported metadata writes are reported; no silent re-encode is performed.
- Audio is copied byte-for-byte before tag writing. Mutagen may rewrite container metadata/padding in the export copy, but the audio codec stream is not decoded/re-encoded. Loudness normalization and crossfades are explicit rendered-master operations and do re-encode that master.
- CUE output in this version supports WAV and MP3 tracks. Per-file track indexes begin at 00:00:00. CUE support varies among players and is not created for other formats.
- Continuous mixing reads the source copies through FFmpeg and normalizes audio to stereo 44.1 kHz. Crossfade duration is capped at 12 seconds. Loudness target is −14 LUFS / −1 dBTP; inspect the result for program-specific needs.
- Artwork input is limited to JPEG/PNG, 20 MiB and 16 megapixels to keep image editing bounded on low-memory laptops. Project-owned artwork is stored in `<album>.assets/`; audio remains at its existing path.

## Interoperability checks

Automated tests use Mutagen to read tags and extracted artwork, FFprobe to inspect audio streams and duration, and a standard M3U8/CUE parser assertion. They do not claim a GUI playback test in Quod Libet or VLC unless those applications are installed and manually exercised on the target system. Playlist and tag behavior follows common formats, but artwork presentation is ultimately player-dependent.

The Debian package depends on `python3-mutagen`; `scripts/deps.sh` installs it. Mutagen is GPL-2.0-or-later, maintained in the Quod Libet project, and uses only the Python standard library. See `THIRD_PARTY_NOTICES.md` for dependency attribution.
