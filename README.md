# Fusion Studio · 0.1 alpha 2

A local arrangement editor for Debian 13 amd64. Native Qt widgets, Python 3, NumPy and Debian FFmpeg. No login, external assistant or network needed to edit. GPL-3.0-only. This is an evaluation build. Keep backups. Use trusted local projects and media.

## Mixing workspace

Use **Library** to collapse the browser and drag the panel dividers to resize. Click the ruler, select a forward clip and choose **Use cursor** to correct beat 1. Key estimates include Camelot codes when available. **Eco** lowers drawing frequency and limits the media queue to one worker.

Ctrl-click two clips and choose **Transition**. The earlier clip stays fixed unless you selected a designated backing clip, which always stays fixed. Choose the number of beats and review the actual overlap. **Apply + audition** matches the incoming tempo and phase and plays the overlap with surrounding context. Undo restores the placement and rate. Clear crossfade removes just the fades. The meter shows the queued audio peak.

See [workflow comparison, measurements and developer skill instructions](docs/UPGRADE.md). These changes are on the review branch. The installation block below follows the default branch. To try this branch, add `--branch upgrade/desktop-playback` after `--depth 1` and use `sudo apt install --reinstall -y ./*.deb` if Alpha 2 is already installed.

## Install or update on Debian 13 (amd64)

You need read access to this private repository and sudo on Debian. Paste this block into a terminal. If prompted, sign in through your browser with the GitHub account that has access. It downloads the repository into a temporary directory, packages the Python app without compiling anything, and lets APT install the app and its dependencies.

```bash
(
  set -e
  sudo apt update
  sudo apt install -y git gh ca-certificates
  gh auth status --hostname github.com >/dev/null 2>&1 || gh auth login --hostname github.com --web --git-protocol https
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  gh repo clone Eandab0t/FusionStudio "$work/FusionStudio" -- --depth 1
  cd "$work/FusionStudio"
  sh scripts/build.sh
  sudo apt install -y ./*.deb
)
```

Already downloaded the Debian package? Run this instead from the folder containing the file.

```bash
sudo apt install ./fusion-studio_0.1.0-alpha2_amd64.deb
```

## Launch

Open **Fusion Studio** from the desktop menu or run this as your normal user.

```bash
fusion-studio
```

## Uninstall

Close Fusion Studio, then paste this command. Your projects, music, stems, optional models and cache stay in place.

```bash
sudo apt remove -y fusion-studio
```

On Wayland, install `qtwayland5` if needed or use XWayland. If playback is silent, check the system output and application volume.

# Media acquisition and conversion · Alpha 2

## Getting started

Choose Download Media on the toolbar. For conversion only, go directly to Convert local files. It works offline without yt-dlp. To enable downloads open Tools, review the version and approve Install / repair verified downloader. A 3.2 MB wheel is downloaded from PyPI into your user profile. No pip or root is required. The button repairs the version pinned to this build. New pins ship with reviewed application updates. Debian supplies FFmpeg, FFprobe and FFplay. Tools shows versions and flags missing dependencies. Repair these via the Debian package manager.

### Download

1. Paste one trusted HTTP(S) media link per line. Prefer HTTPS. Confirm you have permission and that the platform permits downloading. Changing the links resets confirmation. No login, cookie import, DRM bypass, playlist crawling or live recording is provided.
2. For a single link, Get details requests its title, duration, available streams and an optional HTTPS thumbnail. Some direct files provide very little information. A missing thumbnail is harmless. A specific stream overrides the automatic video height limit. Use Automatic stream to let yt-dlp choose audio or video plus sound.
3. Choose Audio only or Video + audio. Select a container and destination. Auto rate and bitrate allow compatible streams to be copied. FLAC avoids another lossy audio encode but cannot restore discarded detail. WAV uses 24-bit PCM when re-encoding. MP3, M4A, OGG and Opus normally use LAME, AAC, Vorbis and Opus. MP4 and MKV normally encode H.264, WebM uses VP9. Incompatible streams are converted. Leave space for source and output.
4. Queue download. The manager starts two background tasks by default. Choose 1–4 workers. Details, media operations and auto-analysis share this limit. Rows show status, estimated stage progress, and download speed, ETA and size when reported. For merged formats the estimate may restart between streams. Cancel signals the worker and stops the active subprocess. A blocked setup request or thumbnail read may take until timeout. Retry failed or cancelled jobs during the same session.
5. Auto-import + analyze places completed media in the current library without adding clips. When disabled use Library + analyze. Timeline explicitly adds a clip at zero. Set backing adds a new clip and adopts its tempo if known. Use this once instead of Timeline to avoid duplicate placement. Vocals, Instrumental and Four stems require the optional local Demucs setup described in the README. These actions use Balanced and return results to the library. Open folder reveals the file directory. Closing the panel leaves jobs running. Finish or cancel before quitting Fusion Studio.

### Convert or import a section

Choose local files in the converter. Batch settings apply to all items. From and To are seconds into the source, with zero in To meaning end. Choose an output folder, set metadata if needed, then Queue conversion. Auto-import analyzes only the rendered portion. Use Timeline to place it explicitly. For web links the full input is acquired first. Trimming, resampling and filters require decoding. Audio bitrate does not affect lossless formats. Opus output accepts Auto or 48 kHz. Normalize targets −16 LUFS using one-pass loudnorm, not a guaranteed two-pass measurement. Shorten silence is audio-only and can change musical timing. It detects quiet sections near −50 dB. Leave it off for beat-sensitive edits. Output names gain numbered suffixes on collision. Originals are never replaced.

### Storage, privacy and limits

The last 100 successes keep local paths and hashed job identities in ~/.local/share/fusion-studio/media-history.json. Clear history forgets these without deleting media. URLs are held in process memory for session retry, visible to local process inspection during requests, and not stored as URL fields in history. Downloads contact the source, its redirects, CDNs and possibly a thumbnail host. Setup contacts files.pythonhosted.org. No Fusion Studio telemetry, account or cloud processing. Local conversion and subsequent editing need no network. Only use trusted links. The worker is process-isolated, not a network sandbox. URLs and redirects could reach internal hosts. Do not expose this as a public service.

Exact URL or local file fingerprint plus output settings identify duplicates. Different URLs for identical content can evade this. Network availability, extractor support, rate limits and system runtimes vary. YouTube and Shorts may need extra supported JavaScript runtimes and yt-dlp-ejs. These are not bundled. SoundCloud, Internet Archive and other supported sites are candidates, not certified integrations. Use an authorized direct file if the source offers one. Playlist expansion is deliberately disabled. Video requires sound. Default output is ~/Downloads/Fusion Studio on a filesystem supporting hard links. The free-space preflight checks 32 MiB, not the final required size. On failure temporary files are cleaned during normal unwinding. A hard crash may leave a hidden .fusion-* staging directory.

## First mix

1. Drag local MP3, WAV, FLAC or OGG audio onto the timeline, or use Import. Each song gets a lane until all 16 are occupied. Further imports may overlap on lane 16. Search and double-click library rows to reuse audio. Preview plays the original. Stop returns to zero.
2. Select the backing clip. Confirm Source BPM and First beat (seconds into the file). Check the estimated pulse by ear. Tap repeatedly, type BPM, or halve/double an octave error. Click Set backing. It adopts the clip's current rate and phase. A star identifies the protected clip. Sync all skips it. Changing master BPM retimes synced clips, leaving their starts fixed. Re-align if necessary.
3. Select another clip and press Sync. This sets speed to master BPM divided by its source BPM and aligns a beat. If an earlier beat would place the file before zero, it uses the next beat. Beat or Bar only changes placement. Use Free for fine timing or quarter beat, beat or bar snap for dragging. The initial beat is a pulse estimate, not a verified downbeat. Isolated vocals, live drummers and tempo changes need manual correction.
4. Optionally mark existing vocals or use Separate with a configured local installation. Mute the original lane by clicking its name. Separation works on the whole file. Align and sync new clips independently. The alpha does not inherit trims or effects.
5. Drag clip body to move or edges inward to trim. Ctrl-click to move several together. Seek on the ruler, then S to split. Split twice for regional effects. Use Duplicate for rendered repeats. Loop clip repeats the mix over the selected span. Up to 30 seconds can repeat from buffered PCM. Longer loops restart the decoder.
6. Use Pitch st (0.01 semitone steps), Keep pitch and Speed. Match key offers a tonic shift for confirmation. Check mode and tuning manually. Quick Effects toggle in click order. Room uses short reflections. Level is dynamic leveling. Reverse buffers a clip in RAM. Echo tails stop at the clip boundary. Arrangement edits refresh after the queued audio. Restart auditions, loops or library previews to hear changes. Click lane headers for name, solo, mute and level.
7. Space plays or pauses. Save a .fusion project. Export to a new WAV, FLAC or MP3. Solo lanes to isolate them. Set the time bounds for a section. Existing output files are refused. Use a Linux filesystem supporting hard links. Output uses stereo with a sample limiter. Allow extra gain margin for lossy encoding.
8. Ctrl+I/O/S import/open/save. Ctrl+Z/Y undo/redo. Ctrl+C/V copy/paste at playhead. Ctrl+D duplicate. Delete removes clips. Guide is available from the toolbar.

## Sample Mode and gain keyframes

Select a clip and turn on **Sample Mode** in the inspector. The repeat starts at the clip's source in-point and uses up to 30 seconds. Trim the clip first to choose a shorter repeat. Drag its right edge to extend the repeat across the arrangement, or enter **Length (seconds)**. Turning Sample Mode off returns to one copy of the sample. Looping plays and exports from the same graph. Long spans use one repeat buffer rather than one decoder per repeat.

In the inspector, **Gain keyframes** has Add at playhead, one-second fades, and Clear. Double-click below the title on a selected clip to place a point. Drag a point to change its position and level. Right-click a point to remove it. Levels range from silence to the clip's normal gain. The track header, hover cursor and status line distinguish moving, trimming, extending and editing gain. Fades replace the clip's current gain envelope. Quick Effects remain available for additional processing.

## Optional tools

Open **File → Optional tools** to install or remove the media downloader and CPU stem separator. These actions confirm the component and restart Fusion Studio on success. Saved projects reopen, and unsaved edits reopen through recovery. Finish active jobs before restarting. Downloaded files, generated stems and projects stay on disk.

The managed separator downloads Demucs and CPU-only PyTorch into a private environment and verifies the 84 MB official HTDemucs checkpoint against a pinned SHA-256. Allow at least 2 GiB free for installation. Separation takes place locally and may use substantial CPU and memory. Start with Fast on a low-memory device. Existing manually configured Demucs installations remain usable. See the upstream [Demucs repository](https://github.com/facebookresearch/demucs).

## Files and recovery

Version 1 JSON contains version, bpm, master gain in dB, back (clip ID), files (absolute local paths), lanes (name/gain/mute/solo), and clips. Each clip has a unique id, path, zero-based lane, timeline start, source src and length in seconds, bpm, offset, key, speed ratio, pitch in semitones, lock, sync, gain, ordered fx names, optional fade seconds and vocal flag. No audio is embedded. Recovery after edits uses ~/.cache/fusion-studio/recovery.json. One editing instance at a time. A clean discard clears recovery. For missing files select the unavailable library row and Relink missing. Analysis cache keys use path, size and modification time. Analyze resets source corrections. Generated audio lives under ~/.cache/fusion-studio/stems and projects can reference it. Back it up before clearing any cache. Avoid sharing private paths or source media. Never use an untrusted project, executable, or model. No Mixtopia format compatibility.

## Development and packaging

    sudo scripts/deps.sh
    scripts/check.sh
    /usr/bin/python3 fusion.py
    scripts/build.sh

Run from the repository root. The package ships the readable Python source directly. Build twice and compare sha256sum on the same Debian toolchain. Do not publish without reviewing STATUS.md, licenses and the listening checklist. See docs/RESEARCH.md, THIRD_PARTY_NOTICES.md and .github/workflows/linux.yml.
