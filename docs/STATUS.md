# Alpha 12 status

Candidate source branch: `beta9-integration` · draft PR #48 to `main` · package version `0.1.0~alpha12`.

## GitHub issues #32–#46

| Issue | State in this candidate |
|---|---|
| #32 | Open — not included in this integration |
| #33 | Open — not included in this integration |
| #34 | Open — not included in this integration |
| #35 | Open — not included in this integration |
| #36 | In PR #48 — test/build scripts honor the selected Python interpreter |
| #37 | Open — not included in this integration |
| #38 | Open — not included in this integration |
| #39 | In PR #48 — Performance settings tab and separate Extensions hub |
| #40 | In PR #48 — preview quality controls and optional rate-limited drag scrubbing |
| #41 | Open — not included in this integration |
| #42 | In PR #48 — local user extension discovery, explicit load/unload and author guide |
| #43 | Open — not included in this integration |
| #44 | Open — not included in this integration |
| #45 | In PR #48 — linked Beat Lab song blocks, longer-than-16-bar project/kit persistence and Studio rendering |
| #46 | In PR #48 — Prefabs source links, local manual import with prefilled provenance, and explicit license warnings |

Issues marked “In PR” remain open on GitHub until a maintainer reviews and merges the PR. No merge is performed by this candidate build.

## Included work outside those issues

- The editor Jobs view exposes per-job status/progress, cancellation, recent completion state, and collision protection for output files and album destinations. Media downloads/conversions continue to use their existing queue.
- Effects Rack is not implemented. A short plan is prepared separately and awaits Eandab0t's approval.

## Alpha limits and test scope

- The package is a prerelease candidate, not a stable release. Keep backups of project files and test it on copies of audio.
- Physical Surface Pro 7 testing has not been performed. Battery endurance, power draw, sustained temperature, touchscreen behavior, and real audio-device latency/underruns are unverified.
- Network-dependent downloader tests are skipped unless a verified local yt-dlp wheel is supplied. Website extraction behavior is not part of this offline check.
- Offscreen Qt tests verify widget behavior at 1280×720; they do not replace interactive X11/Wayland or high-DPI hardware testing.
- Stem separation requires the optional locally installed model and has not been validated on the Surface in this candidate.

See [Alpha 12 validation](ALPHA12.md) for the candidate test log and package details.
