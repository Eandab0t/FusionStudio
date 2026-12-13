#!/bin/sh
set -eu
apt-get update
apt-get install -y --no-install-recommends python3 python3-numpy python3-pyqt5 ca-certificates ffmpeg qtwayland5 fonts-dejavu-core dpkg-dev
