# Distribution boundary

Fusion Studio 0.1 alpha is independent GPL-3.0-only software. See LICENSE. Source files are shipped uncompiled in /usr/share/fusion-studio. No upstream editor, commercial assets, songs, external font files or model weights are included. No affiliation with DJ.Studio. The icon is original vector geometry. The package relies on separately installed Debian packages.

|Component|License / scope|Reference|
|---|---|---|
|CPython 3 and standard library|PSF License and included component notices|https://docs.python.org/3/license.html|
|PyQt5|GPL v3 Debian build|https://www.riverbankcomputing.com/software/pyqt/license|
|Qt 5 Widgets, Gui, Core and optional Wayland platform plugin|LGPLv3 / GPL options per module|https://www.qt.io/licensing/open-source-lgpl-obligations|
|NumPy including pocketfft|BSD-3-Clause and bundled notices|https://numpy.org/doc/stable/license.html|
|FFmpeg, FFprobe, FFplay|Debian GPL-enabled distribution, upstream LGPL with optional GPL components|https://ffmpeg.org/legal.html|
|Rubber Band via FFmpeg|GPL v2 or later or commercial|https://breakfastquay.com/rubberband/license.html|
|LAME via FFmpeg|LGPL|https://lame.sourceforge.io/|
|SDL2 via FFplay|zlib|https://www.libsdl.org/license.php|
|DejaVu Sans system font|Bitstream Vera terms plus public-domain changes|https://dejavu-fonts.github.io/License.html|
|Optional Demucs CLI|MIT for source, no checkpoint license assumed|https://github.com/facebookresearch/demucs/blob/main/LICENSE|
|Mutagen|GPL-2.0-or-later; system `python3-mutagen`, Python standard library only|https://github.com/quodlibet/mutagen|

See /usr/share/doc/<package>/copyright on the target for exact Debian build terms and transitive dependencies. dpkg-deb is a GPL build tool. CI uses actions/checkout and actions/upload-artifact under MIT. FFT-based analysis uses the published Krumhansl–Kessler key profiles (Krumhansl, Cognitive Foundations of Musical Pitch, 1990). No third-party inference runtime is packaged. Verify each model, training provenance and permitted uses separately before adding any download or redistribution feature.

## Alpha 2 media tools
Optional yt-dlp 2026.12.12 PyPI wheel, Unlicense per package metadata. https://pypi.org/project/yt-dlp/2026.12.12/ . Downloaded on request, not bundled. SHA-256 76b13e5485f34841bf10807be1103bb9d8e0551c0aef9aedbfd0e8eb69d9d974. Conversion uses Debian FFmpeg including system encoders x264 (GPL), libvpx (BSD), Vorbis and Opus (BSD-style), native AAC, FLAC and PCM. See Debian package notices for exact build terms. No gallery-dl or graphical downloader source included.

The review branch accesses the system SDL2 library directly through Python ctypes for queued audio. SDL2 uses the zlib license. No binary is bundled. See https://wiki.libsdl.org/SDL2/SDL_QueueAudio and the installed Debian libsdl2-2.0-0 copyright file.

Optional CPU stem tooling downloads Demucs 4.0.1, Torch and Torchaudio 2.8 CPU wheels from their upstream package indexes, with separate package licenses. The HTDemucs checkpoint is obtained directly from Meta's published model host and checked by SHA-256. No weights or optional runtime are distributed in the Fusion Studio package. Demucs source uses MIT. See https://github.com/facebookresearch/demucs and https://pytorch.org/.
