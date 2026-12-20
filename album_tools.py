"""Small, non-destructive album renders built on Fusion Studio's mix graph."""
import re
import tempfile
from contextlib import nullcontext
from pathlib import Path

from engine import FF, graph, number
import jobs


def validate_sections(sections, total):
    total = number(total, .001, 86400)
    if not 1 <= len(sections) <= 100:
        raise ValueError("An album needs 1–100 track sections.")
    result = []
    for item in sections:
        title = str(item.get("title", "")).strip()
        start, stop = float(item.get("start", 0)), float(item.get("stop", 0))
        if not title or len(title) > 160:
            raise ValueError("Every album track needs a title of 1–160 characters.")
        if not (0 <= start < stop <= total):
            raise ValueError(f"Track range for {title!r} must be inside the arrangement.")
        result.append({"title": title, "start": start, "stop": stop})
    return result


def _filename(index, title, ext):
    name = re.sub(r"[^\w .()-]+", "_", title, flags=re.UNICODE).strip(" .") or "Track"
    return f"{index:02d} - {name}.{ext}"


def _encoder(ext, bitrate):
    if ext == "mp3":
        return ["-c:a", "libmp3lame", "-b:a", f"{bitrate}k"]
    if ext == "flac":
        return ["-c:a", "flac"]
    if ext == "wav":
        return ["-c:a", "pcm_s24le"]
    raise ValueError("Choose WAV, MP3 or FLAC.")


def _tags(title, artist, album, track=None):
    pairs = [("title", title), ("artist", artist), ("album", album)]
    if track is not None:
        pairs.append(("track", track))
    args = []
    for key, value in pairs:
        if value:
            args.extend(["-metadata", f"{key}={value}"])
    return args


def render_album(folder, ext, rate, bitrate, album, artist, sections, clips,
                 master, tracks, continuous, cancel, report):
    """Render an ordered track set and optionally one gapless continuous master."""
    folder = Path(folder).expanduser().resolve()
    if not folder.is_dir():
        raise ValueError("Choose an existing output folder.")
    if ext not in ("wav", "mp3", "flac"):
        raise ValueError("Unsupported album format.")
    rate = int(rate)
    if rate not in (44100, 48000):
        raise ValueError("Sample rate must be 44100 or 48000 Hz.")
    sections = validate_sections(sections, max((c["start"] + c["length"] / c["speed"] for c in clips), default=0))
    album = str(album).strip()[:160]
    artist = str(artist).strip()[:160]
    if not album:
        raise ValueError("Enter an album title.")
    destinations = []
    if continuous:
        destinations.append(folder / f"{_filename(1, album + ' - Continuous', ext)}")
    if tracks:
        destinations.extend(folder / _filename(i, section["title"], ext)
                            for i, section in enumerate(sections, 1))
    if len(set(destinations)) != len(destinations):
        raise ValueError("Track titles produce duplicate output filenames; edit the titles.")
    existing = [str(path) for path in destinations if path.exists()]
    if existing:
        raise ValueError("Choose unused output names; existing files are protected: " + existing[0])

    created = []
    try:
        encoder = _encoder(ext, bitrate)
        track_offset = 1 if continuous else 0
        temporary = tempfile.TemporaryDirectory(prefix="fusion-album-", dir=folder) if continuous else nullcontext(None)
        with temporary as temp:
            wavs = []
            for index, section in enumerate(sections, 1):
                if cancel.is_set():
                    raise InterruptedError("Cancelled")
                report(f"Rendering album section {index}/{len(sections)} • {section['title']}")
                duration = section["stop"] - section["start"]
                if continuous:
                    wav = Path(temp) / f"part-{index:03d}.wav"
                    args = graph(clips, master, section["start"], section["stop"], rate, offline=True)
                    jobs.export(wav, args, ["-c:a", "pcm_s24le"], duration, cancel, report)
                    wavs.append(wav)
                if tracks:
                    destination = destinations[track_offset + index - 1]
                    if continuous:
                        args = FF.copy() + ["-i", str(wavs[-1]), "-map", "0:a:0", "-ar", str(rate)]
                    else:
                        args = graph(clips, master, section["start"], section["stop"], rate, offline=True)
                    options = encoder + _tags(section["title"], artist, album, f"{index}/{len(sections)}")
                    jobs.export(destination, args, options, duration, cancel, report)
                    created.append(destination)

            if continuous:
                report("Assembling ordered continuous album master…")
                command = FF.copy()
                for path in wavs:
                    command.extend(["-i", str(path)])
                labels = "".join(f"[{i}:a]" for i in range(len(wavs)))
                command += ["-filter_complex", f"{labels}concat=n={len(wavs)}:v=0:a=1[out]",
                            "-map", "[out]", "-ar", str(rate), "-progress", "pipe:1",
                            *encoder, *_tags(album, artist, album), str(destinations[0])]
                jobs.run(command, cancel, report, sum(s["stop"]-s["start"] for s in sections))
                if cancel.is_set():
                    raise InterruptedError("Cancelled")
                created.append(destinations[0])
        return [str(path) for path in destinations]
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        for path in destinations:
            if path.exists() and path not in created:
                # jobs.export publishes atomically; a just-finished output may be
                # present if cancellation raced its return.
                if cancel.is_set():
                    path.unlink(missing_ok=True)
        raise
