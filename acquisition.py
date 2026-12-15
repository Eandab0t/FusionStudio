"""Local conversion and opt-in, pinned yt-dlp worker. No shell or user templates."""

import hashlib, json, os, re, shutil, signal, subprocess as sp, tempfile, threading, time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen
from engine import FF, SAFE

VERSION = "2026.12.12"
URL = "https://files.pythonhosted.org/packages/c8/b0/648ddb4e9c0a03af66f85e363f8034def1ca281c48e73118238e00676299/yt_dlp-2026.12.12-py3-none-any.whl"
DIGEST = "76b13e5485f34841bf10807be1103bb9d8e0551c0aef9aedbfd0e8eb69d9d974"
HOME = Path.home() / ".local/share/fusion-studio"
WHEEL = HOME / ("yt-dlp-" + VERSION + ".whl")
HISTORY = HOME / "media-history.json"
AUDIO = {
    "flac": "flac",
    "mp3": "libmp3lame",
    "wav": "pcm_s24le",
    "m4a": "aac",
    "ogg": "libvorbis",
    "opus": "libopus",
}
VIDEO = {"mp4": "libx264", "webm": "libvpx-vp9", "mkv": "libx264"}


def check_url(s):
    if len(s) > 4096 or any(ord(c) <= 32 or c in "\\" for c in s):
        raise ValueError("Invalid URL characters")
    u = urlsplit(s)
    if (
        u.scheme not in ("http", "https")
        or not u.hostname
        or u.username is not None
        or u.port == 0
    ):
        raise ValueError("Use a direct HTTP(S) URL without credentials.")
    return s


def clean(name):
    return re.sub(r"[^\w .()-]+", "_", str(name))[:52].strip(" .-_") or "media"


def check(cancel):
    if cancel.is_set():
        raise InterruptedError("Cancelled")


def installed():
    return (
        WHEEL.is_file()
        and WHEEL.stat().st_size == 3201786
        and hashlib.sha256(WHEEL.read_bytes()).hexdigest() == DIGEST
    )


def setup(cancel, report):
    HOME.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=HOME) as d:
        path = Path(d) / "wheel"
        with urlopen(URL, timeout=15) as r, path.open("wb") as out:
            while data := r.read(65536):
                check(cancel)
                out.write(data)
                if out.tell() > 3201786:
                    raise ValueError("Unexpected download size")
                report(out.tell() * 100 / 3201786, "Verifying yt-dlp")
        if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
            raise ValueError("Integrity check failed")
        check(cancel)
        os.replace(path, WHEEL)
    return VERSION


def process(args, cwd, cancel, report, progress=None, timeout=3600, proxy=False):
    check(cancel)
    env = dict(PATH="/usr/bin:/bin", HOME=str(cwd), LANG="C.UTF-8", TMPDIR=str(cwd))
    if proxy:
        for name in (
            "HTTPS_PROXY",
            "HTTP_PROXY",
            "NO_PROXY",
            "https_proxy",
            "http_proxy",
            "no_proxy",
            "SSL_CERT_FILE",
            "REQUESTS_CA_BUNDLE",
        ):
            if name in os.environ:
                env[name] = os.environ[name]
    with tempfile.TemporaryFile(dir=cwd) as err, sp.Popen(
        args,
        cwd=cwd,
        env=env,
        stdin=sp.DEVNULL,
        stdout=sp.PIPE,
        stderr=err,
        start_new_session=True,
    ) as p:
        deadline = time.monotonic() + timeout

        def watch():
            while p.poll() is None:
                if cancel.wait(0.1) or time.monotonic() > deadline:
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    return

        threading.Thread(target=watch, daemon=True).start()
        buf = bytearray()
        for line in p.stdout:
            if progress:
                progress(line.decode(errors="replace").strip())
            elif len(buf) < 16_000_000:
                buf.extend(line)
        result = p.wait()
        check(cancel)
        if time.monotonic() > deadline:
            raise TimeoutError("Media operation timed out")
        if result:
            err.seek(max(0, err.tell() - 900))
            msg = re.sub(r"https?://\S+", "[URL]", err.read().decode(errors="replace"))
            raise ValueError(msg.strip()[-450:] or "Media tool failed")
        return bytes(buf)


def ytdlp():
    if not installed():
        raise ValueError("Use Extensions → Install verified downloader first.")
    return [
        "/usr/bin/python3",
        "-I",
        "-c",
        'import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("yt_dlp",run_name="__main__")',
        str(WHEEL),
        "--ignore-config",
        "--no-plugin-dirs",
        "--no-remote-components",
        "--no-cache-dir",
        "--no-playlist",
        "--playlist-items",
        "1",
        "--no-color",
        "--socket-timeout",
        "12",
        "--retries",
        "2",
        "--fragment-retries",
        "2",
        "--abort-on-unavailable-fragments",
        "--no-warnings",
        "--no-write-info-json",
        "--no-write-thumbnail",
        "--no-mtime",
    ]


def inspect_url(url, cancel, report):
    with tempfile.TemporaryDirectory() as d:
        raw = process(
            ytdlp() + ["-J", "--skip-download", "--", check_url(url)],
            d,
            cancel,
            report,
            timeout=60,
        )
    info = json.loads(raw)
    if info.get("_type") in ("playlist", "multi_video") or "entries" in info:
        raise ValueError("Paste individual item links, one per line.")
    if info.get("is_live") or info.get("has_drm"):
        raise ValueError("Live or protected stream unavailable.")
    return info


def thumbnail(info):
    url = info.get("thumbnail") or ""
    if not url.startswith("https://"):
        return b""
    with urlopen(check_url(url), timeout=5) as response:
        data = response.read(2_000_001)
    return data if len(data) <= 2_000_000 else b""


def download(url, info, opt, folder, cancel, report):
    video = opt["format"] in VIDEO
    height = opt["height"]
    filt = f"[height<={height}]" if height else ""
    fmt = ("bv" + filt + "+ba/b" + filt) if video else "ba/b"
    if opt.get("stream"):
        fmt = opt["stream"]
        if not re.fullmatch("[A-Za-z0-9_.-]+", fmt):
            raise ValueError("Unsupported stream identifier")
        if video:
            stream = next(
                (x for x in info.get("formats", []) if x["format_id"] == fmt), {}
            )
            if stream.get("vcodec") == "none":
                raise ValueError("Choose a stream containing video")
            if stream.get("acodec") == "none":
                fmt += "+ba"
        elif any(
            x.get("format_id") == fmt and x.get("acodec") == "none"
            for x in info.get("formats", [])
        ):
            raise ValueError("Choose an audio stream")
    template = "download:%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s|%(progress._total_bytes_str)s"

    def update(line):
        fields = line.split("|")
        if len(fields) == 4:
            try:
                report(
                    float(fields[0].strip().rstrip("%")) * 0.65, "  ".join(fields[1:])
                )
            except ValueError:
                pass

    process(
        ytdlp()
        + [
            "--newline",
            "--progress",
            "--progress-template",
            template,
            "--no-overwrites",
            "--merge-output-format",
            "mkv",
            "-f",
            fmt,
            "-o",
            "source.%(ext)s",
            "--",
            url,
        ],
        folder,
        cancel,
        report,
        update,
    )
    files = [f for f in folder.glob("source.*") if f.is_file() and not f.is_symlink()]
    if len(files) != 1:
        raise ValueError("Expected a single completed media file.")
    return files[0]


def probe(path, cancel):
    if not path.is_file():
        raise ValueError("Local file unavailable")
    return json.loads(
        process(
            [
                "/usr/bin/ffprobe",
                "-v",
                "error",
                *SAFE,
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(path),
            ],
            path.parent,
            cancel,
            None,
            timeout=40,
        )
    )


def convert(src, out, opt, cancel, report, base):
    info = probe(src, cancel)
    audio = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    video = next(
        (
            s
            for s in info["streams"]
            if s["codec_type"] == "video"
            and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    if not audio:
        raise ValueError("Source has no audio stream")
    fmt = opt["format"]
    start = opt["start"]
    stop = opt["stop"]
    length = float(info["format"].get("duration") or 0)
    if start < 0 or (stop and stop <= start) or (length and start >= length):
        raise ValueError("Check start and end seconds")
    duration = (min(stop, length) if stop and length else stop or length) - start
    args = FF + ["-xerror", *SAFE, "-i", str(src)]
    if start:
        args += ["-ss", str(start)]
    if stop:
        args += ["-t", str(stop - start)]
    args += ["-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1"]
    if fmt in VIDEO:
        if not video:
            raise ValueError("Choose a video with sound or select audio output")
        if opt["silence"]:
            raise ValueError("Silence removal is audio-only to avoid video drift.")
        args += ["-map", "0:V:0"]
        if (
            video["codec_name"]
            in (
                ("vp9", "vp8", "av1")
                if fmt == "webm"
                else (
                    ("h264", "hevc", "av1")
                    if fmt == "mp4"
                    else ("h264", "hevc", "vp9", "vp8", "av1")
                )
            )
            and not start
            and not stop
        ):
            args += ["-c:v", "copy"]
        else:
            args += [
                "-c:v",
                VIDEO[fmt],
                "-threads:v",
                "2",
                "-vf",
                "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                "-pix_fmt",
                "yuv420p",
            ]
    effects = []
    if opt["silence"]:
        effects += [
            "silenceremove=start_periods=1:start_duration=0.03:start_threshold=-50dB:stop_periods=-1:stop_duration=1:stop_threshold=-50dB:stop_silence=0.2"
        ]
    if opt["normalize"]:
        effects += ["loudnorm=I=-16:TP=-1.5:LRA=11"]
    if effects:
        args += ["-af", ",".join(effects)]
    codec = AUDIO.get(fmt, "libopus" if fmt == "webm" else "aac")
    compatible = {
        "mp3": ["mp3"],
        "wav": ["pcm_s16le", "pcm_s24le", "pcm_f32le"],
        "m4a": ["aac", "alac"],
        "flac": ["flac"],
        "ogg": ["vorbis", "opus"],
        "opus": ["opus"],
        "webm": ["opus", "vorbis"],
        "mp4": ["aac", "alac"],
        "mkv": ["aac", "opus", "flac", "mp3", "vorbis"],
    }
    copy = (
        not (effects or start or stop or opt["rate"] or opt["bitrate"])
        and audio["codec_name"] in compatible[fmt]
    )
    args += ["-c:a", "copy" if copy else codec]
    if not copy:
        if codec == "libopus" and opt["rate"] not in (0, 48000):
            raise ValueError("Opus requires Auto or 48000 Hz.")
        if opt["rate"] or opt["normalize"]:
            args += ["-ar", str(opt["rate"] or 48000)]
        if codec not in ("flac", "pcm_s24le"):
            args += ["-b:a", str(opt["bitrate"] or 192) + "k"]
    for key in ("title", "artist", "album"):
        value = opt.get(key) or info["format"].get("tags", {}).get(key)
        if value:
            args += ["-metadata", key + "=" + str(value)[:300]]

    def update(line):
        if line.startswith("out_time_us=") and duration > 0:
            try:
                report(
                    base
                    + (99 - base)
                    * min(1, max(0, int(line.split("=")[1]) / 1e6 / duration)),
                    "Converting",
                )
            except ValueError:
                pass

    process(
        args + ["-progress", "pipe:1", "-n", str(out)],
        out.parent,
        cancel,
        report,
        update,
    )
    if not any(s["codec_type"] == "audio" for s in probe(out, cancel)["streams"]):
        raise ValueError("No output audio")


def execute(source, remote, opt, cancel, report):
    folder = Path(opt["folder"]).expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(folder).free < 32 * 1024**2:
        raise OSError("Less than 32 MiB free on output volume")
    with tempfile.TemporaryDirectory(dir=folder, prefix=".fusion-") as d:
        temp = Path(d)
        check(cancel)
        if remote:
            report(0, "Retrieving media details")
            info = inspect_url(source, cancel, report)
            title = info.get("title") or "download"
            src = download(source, info, opt, temp, cancel, report)
        else:
            src = Path(source).resolve()
            title = src.stem
        out = temp / ("result." + opt["format"])
        convert(src, out, opt, cancel, report, 65 if remote else 0)
        check(cancel)
        for i in range(10000):
            name = (
                clean(opt["title"] or title)
                + (" (" + str(i) + ")" if i else "")
                + out.suffix
            )
            dest = folder / name
            try:
                os.link(out, dest)
            except FileExistsError:
                continue
            return dest
        raise ValueError("Too many filename collisions")


STEMS = HOME / "cpu-separator"
MODEL_NAME = "955717e8-8726e21a.th"


def verified_file(url, dest, size, digest, cancel, report):
    total = 0
    sha = hashlib.sha256()
    with urlopen(url, timeout=20) as response, dest.open("wb") as out:
        while chunk := response.read(262144):
            check(cancel)
            total += len(chunk)
            if total > size:
                raise ValueError("Unexpected download size.")
            sha.update(chunk)
            out.write(chunk)
            report(int(total * 100 / size), dest.name)
    if total != size or sha.hexdigest() != digest:
        raise ValueError("Optional tool integrity check failed.")


def setup_separator(cancel, report):
    HOME.mkdir(exist_ok=True, parents=True)
    if STEMS.exists():
        raise ValueError(
            "The managed separator is already installed. Remove it before reinstalling."
        )
    if shutil.disk_usage(HOME).free < 2 * 1024**3:
        raise ValueError("Free at least 2 GiB to stage the CPU separator.")
    with tempfile.TemporaryDirectory(dir=HOME) as d:
        stage = Path(d) / "separator"
        py = stage / "venv/bin/python"
        process(
            ["/usr/bin/python3", "-m", "venv", "--without-pip", str(py.parents[1])],
            d,
            cancel,
            report,
        )
        wheel = Path(d) / "pip-25.3-py3-none-any.whl"
        verified_file(
            "https://files.pythonhosted.org/packages/44/3c/d717024885424591d5376220b5e836c2d5293ce2011523c9de23ff7bf068/pip-25.3-py3-none-any.whl",
            wheel,
            1778622,
            "9655943313a94722b7774661c21049070f6bbb0a1516bf02f7c8d5d9201514cd",
            cancel,
            report,
        )
        pip = [
            str(py),
            "-I",
            "-c",
            'import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("pip",run_name="__main__")',
            str(wheel),
            "--isolated",
            "--disable-pip-version-check",
            "install",
            "--no-cache-dir",
        ]
        report(0, "Installing CPU-only PyTorch and audio runtime…")
        process(
            pip
            + [
                "--index-url",
                "https://download.pytorch.org/whl/cpu",
                "--only-binary=:all:",
                "torch==2.8.0+cpu",
                "torchaudio==2.8.0+cpu",
            ],
            d,
            cancel,
            report,
            proxy=True,
        )
        report(0, "Installing Demucs…")
        process(
            pip
            + [
                "--index-url",
                "https://pypi.org/simple",
                "demucs==4.0.1",
                "soundfile==0.13.1",
            ],
            d,
            cancel,
            report,
            proxy=True,
        )
        models = stage / "models"
        models.mkdir()
        verified_file(
            "https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/" + MODEL_NAME,
            models / MODEL_NAME,
            84141911,
            "8726e21a993978c7ba086d3872e7608d7d5bfca646ca4aca459ffda844faa8b4",
            cancel,
            report,
        )
        (models / "htdemucs.yaml").write_text("models: ['955717e8']\n")
        process(
            [str(py), "-I", "-c", "import demucs.separate, soundfile"],
            d,
            cancel,
            report,
        )
        check(cancel)
        stage.rename(STEMS)
    return "CPU separator and verified model installed."


def remove_optional(kind):
    if kind == "remove-media":
        WHEEL.unlink(missing_ok=True)
    elif STEMS.exists():
        with tempfile.TemporaryDirectory(dir=HOME) as d:
            STEMS.rename(Path(d) / "separator")
    return "Optional component removed. Projects and rendered stems were kept."
