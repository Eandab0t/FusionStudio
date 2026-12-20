# Alpha 12 candidate validation

Version: `0.1.0~alpha12` · branch: `beta9-integration` · PR #48 is a draft and targets `main`.

## Build and tests

The isolated local interpreter was `.tools/venv/bin/python`; no system packages were installed for the test run. Command:

```sh
PYTHON=.tools/venv/bin/python scripts/check.sh
```

Result: exit code 0. Unit suite: **81 tests passed, 2 skipped**. The two skips require a verified local yt-dlp wheel. The offscreen UI suite passed, including the 22-bar Beat Lab arrangement save/reopen/render workflow, the new Prefabs catalog UI at 1280×720, and concurrent editor jobs with input, per-job progress and per-job cancellation. The initial full run hit a transient segmentation fault after the reviewer-polish UI script; `tests/album_dialog.py` passed in isolation and the complete suite passed on immediate rerun.

Qt offscreen diagnostics included routine plugin messages (“This plugin does not support propagateSizeHints()”, “raise()”); these did not fail the tests. These are headless tests, not interactive desktop validation.

## Candidate package

Build from the repository root:

```sh
sh scripts/build.sh
sudo apt install ./fusion-studio_0.1.0-alpha12_amd64.deb
fusion-studio
```

The package contains no user audio, downloaded samples, CC BY-NC recordings, or external model weights. To remove it: `sudo apt remove fusion-studio`. The app and source remain GPL-3.0-only; optional user extensions are trusted local code and are not sandboxed.

## Not measured here

No claim is made for Surface Pro battery savings, thermal behavior, sustained performance, device playback quality, touch usability, or physical audio latency. Use the Surface checklist in the project handoff after installing this candidate.
