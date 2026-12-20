#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
PYTHON=${PYTHON:-/usr/bin/python3}
RUNTIME_PYTHON=/usr/bin/python3
for interpreter in "$PYTHON" "$RUNTIME_PYTHON"; do
  command -v "$interpreter" >/dev/null 2>&1 || { echo "Python interpreter not found: $interpreter" >&2; exit 1; }
  "$interpreter" -c 'import sys,numpy,mutagen,PyQt5.sip; assert sys.version_info >= (3, 11)' || {
    echo "Fusion Studio requires Python 3.11+, NumPy, Mutagen, and PyQt5 for $interpreter." >&2
    exit 1
  }
done
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-1767225600}
root=$(mktemp -d)
chmod 755 "$root"
trap 'rm -rf "$root"' EXIT
mkdir -p "$root/DEBIAN" "$root/usr/share/fusion-studio" "$root/usr/bin" "$root/usr/share/doc/fusion-studio"
cat > "$root/DEBIAN/control" <<END
Package: fusion-studio
Version: 0.1.0~alpha12
Architecture: amd64
Section: sound
Priority: optional
Maintainer: Fusion Studio Development <development@fusion.invalid>
Depends: python3 (>= 3.11), python3-pyqt5, python3-numpy, python3-mutagen, libqt5svg5, ffmpeg (>= 7), libsdl2-2.0-0, ca-certificates, fonts-dejavu-core
Recommends: qtwayland5
Description: Offline timeline editor for local mashups (alpha)
 Arrange overlapping clips, sync, apply filters and export locally.
END
install -m644 engine.py diagnostics_ui.py prefabs.py sampler.py kitpack.py stem_dialog.py beatlab.py song_arrangement.py updates.py jobs.py job_ui.py album_tools.py album_ui.py transport.py acquisition.py manager.py user_extensions.py ui_design.py ui_alignment.py ui_smart_sync.py ui_visualizer.py ui_settings.py fusion.py "$root/usr/share/fusion-studio/"
install -Dm644 scripts/diagnostics.py "$root/usr/share/fusion-studio/scripts/diagnostics.py"
revision=$(git rev-parse --verify HEAD 2>/dev/null || true)
printf '%s\n' "$revision" > "$root/usr/share/fusion-studio/build-revision"
printf '%s\n' '#!/bin/sh' "exec $RUNTIME_PYTHON -sB /usr/share/fusion-studio/fusion.py" >"$root/usr/bin/fusion-studio"
chmod 755 "$root/usr/bin/fusion-studio"
install -Dm644 packaging/fusion-studio.desktop "$root/usr/share/applications/fusion-studio.desktop"
install -Dm644 packaging/fusion-studio.png "$root/usr/share/fusion-studio/fusion-studio.png"
for size in 16 32 256; do
  install -Dm644 "packaging/fusion-studio-${size}.png" "$root/usr/share/icons/hicolor/${size}x${size}/apps/fusion-studio.png"
done
install -m644 README.md THIRD_PARTY_NOTICES.md "$root/usr/share/doc/fusion-studio/"
install -m644 docs/ALBUM_MAKER.md "$root/usr/share/doc/fusion-studio/ALBUM_STUDIO.md"
install -m644 docs/ALPHA12.md "$root/usr/share/doc/fusion-studio/ALPHA12.md"
install -m644 docs/STATUS.md "$root/usr/share/doc/fusion-studio/STATUS.md"
install -m644 docs/PREFABS.md "$root/usr/share/doc/fusion-studio/PREFABS.md"
install -m644 LICENSE "$root/usr/share/doc/fusion-studio/copyright"
find "$root" -exec touch -d "@$SOURCE_DATE_EPOCH" {} +
dpkg-deb --root-owner-group -Zxz --build "$root" fusion-studio_0.1.0-alpha12_amd64.deb
