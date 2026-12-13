#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"
export PYTHONDONTWRITEBYTECODE=1
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
export HOME="$temp" XDG_RUNTIME_DIR="$temp"
./tests/baseline.sh
/usr/bin/python3 -m unittest discover -s tests -v
/usr/bin/python3 tests/desktop.py
