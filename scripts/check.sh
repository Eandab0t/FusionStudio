#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
PYTHON=${PYTHON:-/usr/bin/python3}
command -v "$PYTHON" >/dev/null 2>&1 || { echo "Python interpreter not found: $PYTHON" >&2; exit 1; }
PYTHON=$(command -v "$PYTHON")
export PYTHON
user_site=$("$PYTHON" -c 'import site; print(site.getusersitepackages())')
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
if [ -d "$user_site" ]; then
    export PYTHONPATH="$PYTHONPATH:$user_site"
fi
export PYTHONDONTWRITEBYTECODE=1
"$PYTHON" -c 'import PyQt5.sip' || { echo "Selected Python/PyQt5 ABI mismatch; install PyQt5 for $PYTHON or set PYTHON to the matching interpreter." >&2; exit 1; }
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
runtime="$temp/runtime"
mkdir -m 700 "$runtime"
export HOME="$temp" XDG_RUNTIME_DIR="$runtime"
if [ -n "${FUSION_TEST_WHEEL:-}" ]; then
    mkdir -p "$HOME/.local/share/fusion-studio"
    cp "$FUSION_TEST_WHEEL" "$HOME/.local/share/fusion-studio/yt-dlp-2026.12.12.whl"
    "$PYTHON" -c 'import acquisition as a; assert a.installed()'
fi
./tests/baseline.sh
"$PYTHON" -m unittest discover -s tests -v
"$PYTHON" tests/desktop.py
"$PYTHON" tests/media_desktop.py
"$PYTHON" tests/transport_ui.py
"$PYTHON" tests/automix_ui.py
"$PYTHON" tests/workspace_ui.py
"$PYTHON" tests/frontend_v2.py
"$PYTHON" tests/beatlab_ui.py
"$PYTHON" tests/mpc_ui.py
"$PYTHON" tests/kit_status_ui.py
"$PYTHON" tests/prefabs_online_extension.py
"$PYTHON" tests/mic_recorder_extension.py
"$PYTHON" tests/reliability_ui.py
"$PYTHON" tests/diagnostics_desktop.py
"$PYTHON" tests/reviewer_polish.py
"$PYTHON" tests/album_dialog.py
"$PYTHON" tests/job_concurrency_ui.py
"$PYTHON" tests/prefabs_catalog_ui.py
"$PYTHON" tests/preview_controls_ui.py
"$PYTHON" tests/visualizer_circular_wave_ui.py
"$PYTHON" tests/studio_mix_view_ui.py
