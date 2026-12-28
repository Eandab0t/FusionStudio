# Reliability and architecture update

The baseline is main commit `eb2285c`. The current split of responsibilities is practical for this release. `fusion.py` owns the Qt workspace and project state, `engine.py` owns analysis and the FFmpeg graph, `transport.py` supplies SDL output, and `beatlab.py` and `sampler.py` supply editable patterns and live pad audition. `manager.py` and `acquisition.py` own the optional tools and media queue. Preview and export continue to use the existing native dependencies. A C++ migration needs workload measurements that show which processing to replace.

## What's available

- **Settings** collects searchable links for appearance, keyboard shortcuts, workspace layout, storage and the extension manager. Battery Saver limits the media pool to one and reduces timeline refresh, Balanced restores the normal interval, and High Quality increases the playback update rate. Final export uses the same settings as before.
- **Extensions** uses the existing verified downloader and separator installers, including repair and removal. Beat Lab remains packaged, disabled by default, and lazily imported. Built-in extensions use the existing trusted registration system.
- **Editing** adds edge, playhead and transient snapping, fractional subdivisions, Shift bypass, split at beat or bar, and 4/8/16/32-beat transition presets with Camelot hints. Transient snapping uses cached peak changes and should be checked by ear.
- **Beat Lab Test / Jam** snapshots the current pattern and its undo history. Audition and edit freely, then keep or discard the changes. Saving, exporting and timeline insertion are blocked during a jam.
- **Prefabs** enables a local catalog of user-authorized audio. Import files with creator, source and license details, search by text, preview, send an asset to the timeline or assign it to a Beat Lab pad, and export catalog credits. Imports reference existing files and deduplicate by content hash. Provider catalogs and ZIP ingestion remain open.
- **Media diagnostics** use fixed messages for common failures so commands, credentials, URLs and local paths are excluded from copied and exported reports. Open the provider directly in a browser for required sign-in or verification, and import an authorized local file when appropriate. See the [yt-dlp FAQ](https://github.com/yt-dlp/yt-dlp/wiki/FAQ).

## Project migration and rollback

Project schema 2 preserves all version 1 fields, including unknown extension data and source references. Opening a legacy file migrates it in memory. On the first explicit save over that file, Fusion Studio preserves the original bytes beside it as `.fusion.v1-backup` before atomically replacing the project. If the filesystem does not support hard links, Fusion Studio copies the original bytes to the backup through a temporary file first. Save As leaves the original independently accessible. If saving fails, Fusion Studio keeps the original project intact. Older builds can reopen the backup after copying it to a filename ending in `.fusion`. Updates do not delete media.

Relinking an unavailable library row to a replacement keeps the library entry valid. This includes relinking to a restored file at its original path and relinking a looped Sample Mode clip to a replacement that covers the source repeat but is shorter than the timeline clip. Relinking checks only the source audio the clip uses. A replacement that is too short shows a warning and leaves the project unchanged. Creating or opening a project clears the clip clipboard, and Paste rejects clips whose source file is not in the current project. This prevents clips with no library row or loaded media.

To roll the package back, build commit `eb2285c` and reinstall its Debian package. Before switching versions, save your current work separately. Do not overwrite the v1 backup with a v2 project.

## Cache

Analysis cache keys include the source SHA-256 and analysis version. An in-process stat cache avoids rehashing unchanged files. A renamed source reuses analysis and updates its displayed path and fallback title. Valid hits refresh their eviction age. Set the analysis limit in Settings. It defaults to 2 GiB. Recovery data, imported assets and files used directly by projects are never targeted by this eviction.

Stem lookup uses source content, quality and model configuration, plus the managed checkpoint hash when present. It checks all expected artifacts before reuse. Repairs preserve existing path references. Legacy generated stems remain in place. This update does not impose a total disk quota on stems or projects.

## Performance check

Single runs on the Debian development VM, Intel Xeon Platinum 8573C. Offscreen Qt, dummy SDL, two generated tracks, default profile. Reproduce with `PYTHONPATH=. /usr/bin/python3 scripts/bench.py /tmp/fusion-bench`.

| Metric | Before | After |
|---|---:|---:|
| Startup to window shown | 1.245 s | 0.538 s |
| Idle RSS | 115.2 MB | 115.0 MB |
| Idle CPU during sample window | 0.0% | 0.0% |
| Playback process-tree RSS | 155.0 MB | 154.8 MB |
| Playback CPU | 13.04% | 11.53% |
| Synchronous seek handler | 1.87 ms | 1.76 ms |
| Observed empty queue events | 0 | 0 |

These single observations are sensitive to host load and do not establish a speedup. Physical sound, power draw, 30-minute and eight-track workloads, stem inference, and Surface thermal behavior were not measured in this pass.

## Remaining work

A packaged extension SDK, online Prefabs providers, shared live pad/timeline scheduling, richer Beat Lab arrangement, variable-tempo alignment, and physical validation remain open. Prefabs provider evaluation should start with local assets and opt-in imports. The [Freesound API terms](https://freesound.org/docs/api/terms_of_use.html) apply before catalog integration, and individual asset rights need independent review.
