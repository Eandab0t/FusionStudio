#!/bin/sh
set -eu
export QT_QPA_PLATFORM=offscreen SDL_AUDIODRIVER=dummy
/usr/bin/python3 -c 'import numpy;from PyQt5.QtWidgets import QApplication,QWidget;a=QApplication([]);w=QWidget();w.show();a.processEvents()'
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
ffmpeg -v error -f lavfi -i sine=d=1 -af rubberband=tempo=1.2 -c:a libmp3lame "$d/test.mp3"
ffplay -v error -autoexit -nodisp "$d/test.mp3"
