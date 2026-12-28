# Fusion Studio 0.1.0 Beta 1 candidate

This candidate is built from the current `main` line for Debian 13 amd64.

## Changes in this candidate

- A user-cancelled media analysis is now reported as Cancelled in Media Manager, including analysis paths that raise `ValueError` on cancellation.
- Continuous album exports reset each input's timestamps before crossfade and loudness processing to prevent malformed durations from timestamp-origin differences.
- The Debian package name, diagnostics report version, and installed release notes identify the same beta build.
- Includes all current Fusion Studio timeline, Beat Lab, album, extension, media manager, recovery, and project features from the base commit.

## Install and remove

Install the downloaded package with:

```sh
sudo apt install ./fusion-studio_0.1.0-beta1_amd64.deb
```

Launch with `fusion-studio`. Remove with `sudo apt remove fusion-studio`.

Back up important projects before testing. The GitHub Actions Debian 13 job is the automated package and regression gate. Physical laptop battery, sustained thermal behavior, audio-device latency, and real-user sessions still require validation on target hardware.
