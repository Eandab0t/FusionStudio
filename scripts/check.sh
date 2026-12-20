#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
/usr/bin/python3 -c 'import PyQt5.sip' || { echo "System Python/PyQt5 ABI mismatch; install Debian python3-pyqt5." >&2; exit 1; }
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
export HOME="$temp" XDG_RUNTIME_DIR="$temp"
if [ -n "${FUSION_TEST_WHEEL:-}" ]; then
    mkdir -p "$HOME/.local/share/fusion-studio"
    cp "$FUSION_TEST_WHEEL" "$HOME/.local/share/fusion-studio/yt-dlp-2026.12.12.whl"
    /usr/bin/python3 -c 'import acquisition as a; assert a.installed()'
fi
./tests/baseline.sh
/usr/bin/python3 -m unittest discover -s tests -v
/usr/bin/python3 tests/desktop.py
/usr/bin/python3 tests/media_desktop.py
/usr/bin/python3 tests/transport_ui.py
/usr/bin/python3 tests/automix_ui.py
/usr/bin/python3 tests/workspace_ui.py
/usr/bin/python3 tests/frontend_v2.py

/usr/bin/python3 tests/beatlab_ui.py

/usr/bin/python3 tests/mpc_ui.py

/usr/bin/python3 tests/reliability_ui.py

/usr/bin/python3 tests/diagnostics_desktop.py
/usr/bin/python3 tests/reviewer_polish.py
/usr/bin/python3 tests/album_dialog.py
/usr/bin/python3 tests/job_concurrency_ui.py
