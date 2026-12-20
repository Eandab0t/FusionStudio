#!/bin/sh
set -eu
apt-get update
apt-get install -y --no-install-recommends python3 python3-numpy python3-pyqt5 python3-mutagen libqt5svg5 ca-certificates ffmpeg libsdl2-2.0-0 qtwayland5 fonts-dejavu-core dpkg-dev
