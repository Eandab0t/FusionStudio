# Fusion Studio

![Fusion Studio app icon](packaging/fusion-studio-32.png) **Fusion Studio by Eandab0t** · Offline DJ mixing for Linux

Fusion Studio is a native Linux editor for building DJ mixes and mashups. Arrange songs on a multitrack timeline, sync beats, loop samples, and shape transitions. Core editing and export run locally on Debian 13 (amd64).

**Alpha software.** Keep backups of important projects. Fusion Studio is independent of DJ.Studio. Licensed under [GPL-3.0-only](LICENSE).

![Fusion Studio showing a looped sample and gain keyframes](docs/bench/sample-mode.png)

## Install or update

On Debian 13 (amd64), open a terminal and paste the block below. It builds a Debian package from the default branch and installs it with APT. If GitHub prompts you to sign in, use an account with repository access.

```bash
(
  set -e
  sudo apt update
  sudo apt install -y git gh ca-certificates
  gh auth status --hostname github.com >/dev/null 2>&1 ||
    gh auth login --hostname github.com --web --git-protocol https
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  gh repo clone Eandab0t/FusionStudio "$work/FusionStudio" -- --depth 1
  cd "$work/FusionStudio"
  sh scripts/build.sh
  sudo apt install --reinstall -y ./*.deb
)
```

For the Alpha 12 candidate, download `fusion-studio_0.1.0-alpha12_amd64.deb` from the GitHub pre-release and run `sudo apt install ./fusion-studio_0.1.0-alpha12_amd64.deb` in its download folder. Launch it from the desktop menu or run `fusion-studio`. See [Alpha 12 status and limits](docs/STATUS.md).

Launch **Fusion Studio** from the desktop menu or run `fusion-studio`.

## Check for updates

Choose **Help → Check for updates** to compare the installed Git commit with the private repository’s `main` branch. Turn on **Help → Check for updates automatically** to check shortly after launch and every 15 minutes while Fusion Studio is open. The check needs internet access and a GitHub CLI sign-in with repository access. The install command above sets up GitHub CLI.

When an update is available, **Help → Update instructions** opens this README. Run the install command again to apply the update. Editing works offline, and update checks leave installed files and project data untouched.

## Make your first mix

1. Click **Import** or drop local audio onto the timeline. Preview songs from the library.
2. Select the backing clip and choose **Mix → Set backing**. Select another clip and choose **Mix → Sync**. If the grid is off, correct the source BPM or place the playhead on the downbeat and click **Use cursor**.
3. Ctrl-click two clips and choose **Mix → Transition**. Pick an overlap length, then **Apply + audition** to hear the beat-matched equal-power crossfade.
4. For repeats, enable **Sample Mode** in the clip inspector and drag the right edge or enter a length. The source segment is limited to 30 seconds. The arrangement can repeat that segment for longer.
5. Open **Gain keyframes** in the inspector for one-second fades, or double-click below a selected clip's title to add a point. Drag points to change timing or gain. Right-click a point to delete it.
6. Use **Space** to play or pause. Save your `.fusion` project, then export to WAV, MP3, or FLAC. Projects reference source files by path.

**Eco** reduces timeline redraw frequency and limits media workers. **Settings → Performance** also lets you trade preview quality for CPU use; optional playhead audition is off by default and coalesces short preview ticks. Final export quality is unaffected. **Library** collapses the browser when you need more timeline space.

## Beat Lab sample kits

Beat Lab can import and export portable `.fskit` sample kits and linked A–F song arrangements. Song arrangements persist with the project, support up to 32 bars, and render through the existing offline sampler. WAV source material is stored once by content hash, and kit metadata carries source attribution and license notes. See [Beat Lab documentation](docs/BEAT_LAB.md) for format and resource limits. The Alpha 8 code contains no third-party or user-provided song recordings.

## Customize the workspace

**View → Workspace layout** switches between Studio, Timeline Focus, Library, Automation, Compact, and Touchscreen. Save the panel arrangement to create a layout you can rename or delete. **View → Appearance** adjusts UI font size, accent, and contrast. Preferences are local to your account.

Press **Ctrl+K** for the command palette. **View → Keyboard shortcuts** lets you reassign commands, reset bindings, and import or export JSON. Shortcuts pause while a text editor has focus.

For keyboard access, choose **Edit → Select timeline clip**. Use **Edit → Clip color** to recolor selected clips, or reset them to their lane colors. **Lane controls** sets the lane color with a hex value. Open **Gain keyframes → Edit points** to enter percentages, copy or paste rows, or choose Linear or Hold interpolation.

## Draft a mix automatically

Select 2–100 analyzed tracks in the library and click **Automix**. Set a target BPM and overlap in beats. Keep library order or rank subsequent tracks by Camelot compatibility and tempo. The first selected row in library order stays first. Review the draft's timing and rates, then apply it as editable clips with a single undo. Fusion Studio appends the draft after existing material. If the starting track needs a different position, change the library sort or arrange manually.

Automix uses whole tracks and estimated steady beats. It asks you to choose a closer tempo or omit tracks that need a large stretch, and flags unknown or incompatible keys in the review. Tracks with weak beat estimates need manual arrangement. Listen to each generated transition before export.

**Mix → Check mix levels** renders an offline analysis of audible lanes and reports integrated LUFS and true peak after limiting. It leaves project gain and files as they are. **Mix → Tracklist** creates a copyable list of audible clip start times.

**Mix → Album Maker** opens Album Studio. Import local audio or media referenced by a `.fusion` project, drag tracks into order, edit individual or selected metadata, crop album art, and save a reopenable `.falbum` project. Export creates tagged copies (never rewrites source files), verifies tags and embedded art, and can produce separate tracks, a gapless continuous master, M3U8/CUE files, a portable folder and ZIP. Loudness normalization and optional crossfades apply to the continuous render. **Create from arrangement…** retains the original mix-range renderer. Longer work runs in the background. See the [Album Studio guide](docs/ALBUM_MAKER.md) for format limits and workflow.

Independent local work can also continue together: up to two CPU-heavy jobs run concurrently (one in Eco mode), with per-task progress and cancellation in the **Jobs** area. Project replacement and restart wait for active tasks to finish. Media download and conversion jobs have their own queue in the Media workspace.

**Prefabs** is a local catalog and link-out guide for sample sources. It does not download or bundle audio. Import a lawfully obtained local file and keep its source and license information with the catalog entry. CC BY-NC sources are clearly marked as non-commercial only. See the [Prefabs source notes](docs/PREFABS.md).

## Extensions

Open **Extensions → Manage Extensions** to enable or disable optional tools and install or remove the verified downloader and CPU stem separator. Media Downloads and conversion stay in their own workspace. When an installation change completes, Fusion Studio can restart and restore your project, including unsaved edits.

Smart Sync's reviewable whole-song Beat Sync and Pitch Sync workflow is documented in [docs/SMART_SYNC.md](docs/SMART_SYNC.md). The Alpha 9 candidate adds editable beat-map metadata; it does not yet warp audio to a variable-tempo grid. See the [Alpha 9 candidate report](docs/ALPHA9.md).

- **Media downloader** fetches authorized media. The local batch converter works offline without it. See the [media guide](docs/MEDIA.md).
- **Stem separator** installs CPU-only Demucs and verifies the HTDemucs model checksum. Allow at least 2 GiB free for setup. On low-memory devices, try **Fast** first.

Fusion Studio also supports manually installed, opt-in Python UI extensions. A
fresh profile enables none. Open **File → Addons → Open extensions folder** to
see the user data location; review local extension code before enabling it.
Extensions are not sandboxed. See the [extension authoring guide](docs/EXTENSIONS.md)
for the manifest, lifecycle, API limits and a working example.

## Uninstall

```bash
sudo apt remove fusion-studio
```

Your music, projects, rendered stems, and optional tool data stay on disk. Remove optional tools from the app before uninstalling if you also want to free that space.

## Project documentation

- [Changelog](CHANGELOG.md)
- [Alpha 12 status, test results, and known limits](docs/STATUS.md)
- [Design notes and performance measurements](docs/UPGRADE.md)
- [Roadmap](ROADMAP.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)

For development on Debian 13, run `sudo sh scripts/deps.sh`, then `sh scripts/check.sh`. Build the package with `sh scripts/build.sh`. Both scripts accept `PYTHON=/path/to/python`; the package launcher still targets Debian's `/usr/bin/python3`, so the builder checks that runtime's required modules too. The check script keeps a temporary home for test data and includes the selected interpreter's existing user-site packages. See the [development guide](skills/fusion-studio-development/SKILL.md) for repository conventions.

### Beat Lab

Build beats in the optional native step sequencer, chop your own samples, and send the results into the arrangement. [Beat Lab guide](docs/BEAT_LAB.md)

See the [reliability update notes](docs/RELIABILITY.md) for project migration, cache behavior, benchmark results, and rollback.

## Diagnose battery timeline lag

Use **Settings → Diagnostics** or **Help → Diagnostics**. Select a scenario and duration, start a recording, and leave the dialog open or close it while you work. The recording stops at the selected duration or when you choose **Stop recording**. For a useful comparison, record the same drag, scroll, and playback actions at the same zoom and display scaling on battery, on AC power, then again on battery with Eco enabled. Add an idle run for context.

From an installed package, run this command in a terminal while Fusion Studio is open. Python 3 and the normal Debian system interfaces are sufficient.

```sh
/usr/bin/python3 /usr/share/fusion-studio/scripts/diagnostics.py --duration 60 --scenario 'Battery timeline editing' --output fusion-battery.zip
```

From the repository, use `python3 scripts/diagnostics.py`. Durations are 30, 60, 120, and 300 seconds. For an individual JSON report instead of a ZIP, use `--format json --output fusion-battery.json`. Without an output path the terminal prints the selected format. Use new output filenames.

```sh
/usr/bin/python3 /usr/share/fusion-studio/scripts/diagnostics.py --compare fusion-battery.zip fusion-charger.zip fusion-eco.zip
```

Start in the app for timeline, waveform, drag, scrolling, event-loop, and audio metrics. The terminal records hardware and Fusion Studio process-tree measurements and marks internal app metrics unavailable. The app's **Export diagnostic bundle** saves system and performance JSON, a Markdown summary, and a log of named diagnostic events. **Copy Report for ChatGPT Work** copies only that summary. **Open GitHub Performance Issue** opens a prefilled draft for review in your browser. Optional free-text notes stay in the diagnostic window so arbitrary private text cannot leak into exports.

The sampler reads hardware and process counters about once per second on a worker thread. App-only timing hooks run while recording. Timeline FPS means observed paint callbacks during interaction, and input-to-paint latency ends at the start of the paint callback. Neither measures compositor presentation latency. Audio pump timing measures the GUI-side queue work and process-tree CPU includes the decoder. RSS totals can double-count shared pages. Frequency, thermal and battery sensors depend on the kernel and hardware. Direct rendering and acceleration are reported separately when the optional GLX probe can supply them. An unavailable field is shown explicitly. [Interpretation and reproducibility notes](docs/DIAGNOSTICS.md)
