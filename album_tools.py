"""Small, non-destructive album renders built on Fusion Studio's mix graph."""
import base64
import hashlib
import json
import math
import re
import shutil
import tempfile
import zipfile
from contextlib import nullcontext
from pathlib import Path

from engine import FF, graph, number
import jobs

ALBUM_VERSION = 1
ARTWORK_LIMIT = 20 * 1024 * 1024
SUPPORTED_AUDIO = {".mp3", ".wav", ".flac", ".m4a", ".mp4", ".ogg", ".opus", ".aiff", ".aif"}


def empty_album():
    return {"version": ALBUM_VERSION, "title": "Untitled Album", "artist": "",
            "year": "", "genre": "", "comment": "", "artwork": "",
            "tracks": []}


def _track_path(value):
    path = Path(str(value)).expanduser().resolve()
    if path.suffix.lower() not in SUPPORTED_AUDIO or not path.is_file():
        raise ValueError(f"Unsupported or missing audio file: {path.name}")
    return str(path)


def album_track(path, tags=None):
    """Create an editable album row; source audio is only read here."""
    path = _track_path(path)
    tags = tags or read_tags(path)
    return {"path": path, "title": tags.get("title") or Path(path).stem,
            "artist": tags.get("artist", ""), "albumartist": tags.get("albumartist", ""),
            "genre": tags.get("genre", ""), "year": tags.get("year", ""),
            "track": tags.get("track", ""), "disc": tags.get("disc", "1"),
            "comment": tags.get("comment", ""), "duration": tags.get("duration", 0),
            "format": Path(path).suffix.lower().lstrip("."),
            "fingerprint": _quick_fingerprint(path)}


def _quick_fingerprint(path):
    stat = Path(path).stat()
    return hashlib.sha256(f"{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}".encode()).hexdigest()


def _copy_cancel(source, destination, cancel, report, label):
    source, destination = Path(source), Path(destination)
    try:
        with source.open("rb") as src, destination.open("xb") as dst:
            while True:
                if cancel.is_set():
                    raise InterruptedError("Cancelled")
                chunk = src.read(1024 * 1024)
                if not chunk:
                    break
                dst.write(chunk)
        shutil.copystat(source, destination)
        report(label)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def read_tags(path):
    """Read common tags without decoding audio. Mutagen is a packaged dependency."""
    from mutagen import File
    audio = File(path, easy=True)
    if audio is None:
        raise ValueError(f"Mutagen cannot read {Path(path).suffix or 'this'} audio format.")
    tags = audio.tags or {}
    def first(key):
        value = tags.get(key, "")
        return str(value[0]) if isinstance(value, (list, tuple)) and value else str(value or "")
    id3 = {"title": "TIT2", "artist": "TPE1", "album": "TALB", "albumartist": "TPE2",
           "genre": "TCON", "date": "TDRC", "tracknumber": "TRCK", "discnumber": "TPOS"}
    def field(key):
        value = first(key)
        if value or not hasattr(tags, "getall"):
            return value
        frames = tags.getall(id3.get(key, ""))
        return str(frames[0].text[0]) if frames and getattr(frames[0], "text", None) else ""
    return {"title": field("title"), "artist": field("artist"),
            "albumartist": field("albumartist"), "genre": field("genre"),
            "album": field("album"), "year": field("date")[:4], "track": field("tracknumber"),
            "disc": field("discnumber") or "1", "comment": first("comment"),
            "duration": float(getattr(getattr(audio, "info", None), "length", 0) or 0)}


def validate_artwork(path):
    path = Path(path).expanduser().resolve()
    if not path.is_file() or path.stat().st_size > ARTWORK_LIMIT:
        raise ValueError("Artwork must be a readable image no larger than 20 MiB.")
    data = path.read_bytes()
    if data.startswith(b"\xff\xd8\xff"):
        mime, ext = "image/jpeg", ".jpg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime, ext = "image/png", ".png"
    else:
        raise ValueError("Use a JPEG or PNG image for album artwork.")
    return {"path": str(path), "mime": mime, "extension": ext, "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def validate_album(data, require_files=True):
    if not isinstance(data, dict) or data.get("version") != ALBUM_VERSION:
        raise ValueError("Unsupported Album Studio project version.")
    tracks = data.get("tracks")
    if not isinstance(tracks, list) or len(tracks) > 500:
        raise ValueError("An album project must contain at most 500 tracks.")
    clean = empty_album()
    for key in ("title", "artist", "year", "genre", "comment"):
        clean[key] = str(data.get(key, ""))[:512]
    if not clean["title"].strip():
        raise ValueError("Enter an album title.")
    artwork = str(data.get("artwork", ""))
    if artwork:
        if require_files or Path(artwork).expanduser().is_file():
            validate_artwork(artwork)
        clean["artwork"] = str(Path(artwork).expanduser().resolve())
    seen = set()
    for item in tracks:
        if not isinstance(item, dict):
            raise ValueError("Invalid album track entry.")
        if require_files:
            path = _track_path(item.get("path", ""))
        else:
            raw_path = Path(str(item.get("path", ""))).expanduser()
            if raw_path.suffix.lower() not in SUPPORTED_AUDIO:
                raise ValueError("Album track has an unsupported file extension.")
            path = str(raw_path.resolve())
        if path in seen:
            raise ValueError(f"Duplicate audio file: {Path(path).name}")
        seen.add(path)
        track = {"path": path, "title": str(item.get("title", "")),
                 "duration": float(item.get("duration", 0) or 0),
                 "format": str(item.get("format", Path(path).suffix.lower().lstrip("."))),
                 "fingerprint": str(item.get("fingerprint", ""))}
        for key in ("title", "artist", "albumartist", "genre", "year", "track", "disc", "comment"):
            track[key] = str(item.get(key, track.get(key, "")))[:512]
        if not track.get("title", "").strip():
            raise ValueError("Track titles cannot be blank.")
        clean["tracks"].append(track)
    return clean


def scan_audio(paths, title_overrides=None, cancel=None):
    """Read file metadata off the UI thread; return valid rows and per-file errors."""
    title_overrides = title_overrides or {}
    tracks, errors = [], []
    for path in paths:
        if cancel is not None and cancel.is_set():
            raise InterruptedError("Cancelled")
        try:
            track = album_track(path)
            track["title"] = str(title_overrides.get(track["path"], track["title"]))
            tracks.append(track)
        except Exception as exc:
            errors.append(f"{Path(path).name}: {exc}")
    return tracks, errors


def scan_project_media(project_path, cancel=None):
    """Resolve unique media referenced by a .fusion file and read its tags."""
    project_path = Path(project_path).expanduser().resolve()
    try:
        project = json.loads(project_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read Fusion project: {exc}") from exc
    if project.get("version") not in (1, 2) or not isinstance(project.get("clips"), list):
        raise ValueError("Unsupported Fusion project.")
    if len(project["clips"]) > 100_000:
        raise ValueError("Fusion project contains too many clips to scan safely.")
    folder, by_path = project_path.parent, {}
    errors = []
    for clip in project["clips"]:
        if cancel is not None and cancel.is_set():
            raise InterruptedError("Cancelled")
        if not isinstance(clip, dict) or not clip.get("path"):
            continue
        source = Path(str(clip["path"])).expanduser()
        if project.get("portable_media"):
            if source.is_absolute() or ".." in source.parts:
                errors.append("Skipped a project media path outside its portable folder.")
                continue
            source = (folder / source).resolve()
            if not source.is_relative_to(folder):
                errors.append("Skipped a project media path outside its portable folder.")
                continue
        elif not source.is_absolute():
            errors.append(f"Skipped non-absolute project media path: {source.name}")
            continue
        if source.is_file():
            by_path.setdefault(str(source.resolve()), clip.get("title") or source.stem)
        else:
            errors.append(f"Missing project media: {source.name}")
    tracks, scan_errors = scan_audio(list(by_path), by_path, cancel)
    return tracks, errors + scan_errors


def save_album(path, data):
    """Save a portable manifest alongside references to original source files."""
    path = Path(path).expanduser().resolve()
    if path.suffix.lower() != ".falbum":
        path = path.with_suffix(".falbum")
    clean = validate_album(data, require_files=False)
    if clean.get("artwork"):
        assets = path.with_suffix(".assets")
        art = Path(clean["artwork"])
        if not art.is_file():
            clean["artwork"] = ""
        else:
            assets.mkdir(exist_ok=True)
            art_name = "cover" + validate_artwork(art)["extension"]
            cover = assets / art_name
            if art.resolve() != cover.resolve():
                shutil.copy2(art, cover)
            clean["artwork"] = str(Path(assets.name) / art_name)
    clean["saved_at"] = __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds")
    from engine import atomic
    atomic(path, clean)
    return str(path)


def load_album(path):
    path = Path(path).expanduser().resolve()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not open album project: {exc}") from exc
    artwork = data.get("artwork", "")
    if artwork:
        relative = Path(artwork)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Album artwork path must stay inside its project assets folder.")
        data["artwork"] = str((path.parent / relative).resolve())
    return validate_album(data, require_files=False)


def _id3_set(tags, title, artist, album, albumartist, genre, year, track, disc, comment):
    from mutagen.id3 import TALB, TCON, TDRC, TIT2, TPE1, TPE2, TPOS, TRCK, COMM
    mapping = (("TIT2", TIT2, title), ("TPE1", TPE1, artist), ("TALB", TALB, album),
               ("TPE2", TPE2, albumartist), ("TCON", TCON, genre), ("TDRC", TDRC, year),
               ("TRCK", TRCK, track), ("TPOS", TPOS, disc), ("COMM::eng", COMM, comment))
    for key, frame, value in mapping:
        tags.delall(key)
        if value:
            if frame is COMM:
                tags.add(COMM(encoding=3, lang="eng", desc="", text=[value]))
            else:
                tags.add(frame(encoding=3, text=[value]))


def write_tags(path, values, artwork=None):
    """Write common tags and optional front cover to a *copy* of a track."""
    from mutagen import File
    from mutagen.flac import FLAC, Picture
    from mutagen.id3 import APIC
    from mutagen.mp3 import MP3
    from mutagen.mp4 import MP4, MP4Cover
    from mutagen.ogg import OggFileType
    from mutagen.wave import WAVE
    from mutagen.aiff import AIFF
    audio = File(path, easy=False)
    if audio is None:
        raise ValueError(f"Unsupported metadata container: {Path(path).suffix}")
    fields = [values.get(key, "") for key in
              ("title", "artist", "album", "albumartist", "genre", "year", "track", "disc", "comment")]
    if isinstance(audio, (MP3, WAVE, AIFF)):
        if audio.tags is None:
            audio.add_tags()
        _id3_set(audio.tags, *fields)
        if artwork:
            art = validate_artwork(artwork)
            audio.tags.delall("APIC")
            audio.tags.add(APIC(encoding=3, mime=art["mime"], type=3, desc="Cover", data=Path(artwork).read_bytes()))
    elif isinstance(audio, MP4):
        if audio.tags is None:
            audio.add_tags()
        tags = audio.tags
        for key, value in zip(("©nam", "©ART", "©alb", "aART", "©gen", "©day", "trkn", "disk", "©cmt"), fields):
            if key in ("trkn", "disk"):
                try:
                    n, total = (value.split("/", 1) + [""])[:2]
                    tags[key] = [(int(n), int(total or 0))] if n else []
                except ValueError:
                    tags.pop(key, None)
            elif value:
                tags[key] = [value]
            else:
                tags.pop(key, None)
        if artwork:
            art = validate_artwork(artwork)
            kind = MP4Cover.FORMAT_JPEG if art["mime"] == "image/jpeg" else MP4Cover.FORMAT_PNG
            tags["covr"] = [MP4Cover(Path(artwork).read_bytes(), imageformat=kind)]
    elif isinstance(audio, FLAC):
        for key, value in zip(("title", "artist", "album", "albumartist", "genre", "date", "tracknumber", "discnumber", "comment"), fields):
            if value:
                audio[key] = value
            else:
                audio.pop(key, None)
        if artwork:
            art = validate_artwork(artwork)
            picture = Picture()
            picture.type, picture.mime, picture.desc = 3, art["mime"], "Cover"
            picture.data = Path(artwork).read_bytes()
            audio.clear_pictures()
            audio.add_picture(picture)
    elif isinstance(audio, OggFileType):
        for key, value in zip(("title", "artist", "album", "albumartist", "genre", "date", "tracknumber", "discnumber", "comment"), fields):
            if value:
                audio[key] = value
            else:
                audio.pop(key, None)
        if artwork:
            art = validate_artwork(artwork)
            picture = Picture()
            picture.type, picture.mime, picture.desc = 3, art["mime"], "Cover"
            picture.data = Path(artwork).read_bytes()
            audio["metadata_block_picture"] = [base64.b64encode(picture.write()).decode("ascii")]
    else:
        raise ValueError(f"Artwork/tag editing for {Path(path).suffix} is not supported yet.")
    audio.save()
    return read_tags(path)


def _export_album_files(album_data, destination, cancel, report, make_zip=False,
                       playlist=True, cue=False, continuous=False, normalize=False,
                       crossfade=0.0, master_format="wav"):
    """Copy source streams, add tags to copies, and write portable playlist files."""
    album = validate_album(album_data)
    root = Path(destination).expanduser().resolve()
    if root.exists() and not root.is_dir():
        raise ValueError("Choose an output folder.")
    root.mkdir(parents=True, exist_ok=True)
    folder = root / (re.sub(r"[^\w .()-]+", "_", album["title"]).strip(" .")[:100] or "Album")
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"Album export folder already contains files: {folder.name}")
    folder.mkdir(exist_ok=True)
    made = []
    try:
        count = len(album["tracks"])
        names = []
        for index, track in enumerate(album["tracks"], 1):
            if cancel.is_set():
                raise InterruptedError("Cancelled")
            source = Path(track["path"])
            name = _filename(index, track["title"], source.suffix.lstrip(".").lower())
            target = folder / name
            if target.exists():
                raise ValueError(f"Output already exists: {target.name}")
            report(f"Tagging album track {index}/{count} • {track['title']}")
            _copy_cancel(source, target, cancel, report, f"Copied {index}/{count} • {source.name}")
            made.append(target)
            values = {**track, "album": album["title"],
                      "albumartist": track.get("albumartist") or album["artist"],
                      "genre": track.get("genre") or album["genre"],
                      "year": track.get("year") or album["year"],
                      "comment": track.get("comment") or album["comment"],
                      "track": track.get("track") or f"{index}/{count}"}
            art = album.get("artwork") or None
            try:
                write_tags(target, values, art)
            except ValueError as exc:
                if art and "Artwork/tag editing" in str(exc):
                    write_tags(target, values, None)
                    report(f"Artwork not embedded in {source.suffix.upper()}; saved as folder cover instead.")
                else:
                    raise
            verified = read_tags(target)
            if verified.get("title") != values["title"] or verified.get("album") != album["title"]:
                raise ValueError(f"Metadata verification failed for {target.name}.")
            if art and Path(art).is_file():
                art_info = validate_artwork(art)
                if source.suffix.lower() in (".mp3", ".wav", ".flac", ".m4a", ".mp4", ".ogg", ".opus", ".aif", ".aiff"):
                    if not embedded_art_matches(target, art_info["sha256"]):
                        raise ValueError(f"Embedded artwork verification failed for {target.name}.")
            names.append((name, track))
        art_path = album.get("artwork")
        if art_path:
            cover = folder / ("cover" + validate_artwork(art_path)["extension"])
            _copy_cancel(art_path, cover, cancel, report, "Copied album artwork")
            made.append(cover)
        if playlist:
            playlist_path = folder / "Album.m3u8"
            playlist_path.write_text("#EXTM3U\n" + "".join(
                f"#EXTINF:{int(float(t.get('duration') or 0))},{_cue(t['artist'] + ' - ' + t['title'])}\n{name}\n"
                for name, t in names), encoding="utf-8")
            made.append(playlist_path)
        if cue and names:
            if any(Path(name).suffix.lower() not in (".wav", ".mp3") for name, _ in names):
                raise ValueError("This CUE writer supports WAV and MP3 tracks; FLAC CUE compatibility varies by player.")
            cue_path = folder / "Album.cue"
            lines = [f'TITLE "{_cue(album["title"])}"', f'PERFORMER "{_cue(album["artist"])}"']
            for index, (name, track) in enumerate(names, 1):
                file_type = "MP3" if Path(name).suffix.lower() == ".mp3" else "WAVE"
                lines += [f'FILE "{_cue(name)}" {file_type}', f'  TRACK {index:02d} AUDIO',
                          f'    TITLE "{_cue(track["title"])}"',
                          f'    PERFORMER "{_cue(track["artist"] or album["artist"])}"',
                          '    INDEX 01 00:00:00']
            cue_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            made.append(cue_path)
        if continuous:
            if master_format not in ("wav", "flac", "mp3"):
                raise ValueError("Choose WAV, FLAC or MP3 for the continuous master.")
            crossfade = float(crossfade)
            if not 0 <= crossfade <= 12:
                raise ValueError("Crossfade length must be between 0 and 12 seconds.")
            if crossfade and any(float(t.get("duration") or 0) <= crossfade for t in album["tracks"]):
                raise ValueError("Crossfade duration must be shorter than every track in the album.")
            master = folder / f"{_filename(1, album['title'] + ' - Continuous', master_format)}"
            inputs = [folder / name for name, _ in names]
            normalize_after = bool(normalize and len(inputs) > 1)
            if len(inputs) == 1:
                input_graph = FF.copy() + ["-i", str(inputs[0]), "-map", "0:a:0"]
                total_duration = float(album["tracks"][0].get("duration") or 0)
            else:
                command = FF.copy()
                for source in inputs:
                    command.extend(["-i", str(source)])
                chain = []
                for i in range(len(inputs)):
                    chain.append(f"[{i}:a:0]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]")
                if crossfade:
                    last = "a0"
                    for i in range(1, len(inputs)):
                        label = f"x{i}"
                        chain.append(f"[{last}][a{i}]acrossfade=d={crossfade:.3f}:c1=qsin:c2=qsin[{label}]")
                        last = label
                    chain.append(f"[{last}]anull[out]")
                    total_duration = sum(float(t.get("duration") or 0) for t in album["tracks"]) - crossfade*(len(inputs)-1)
                else:
                    chain.append("".join(f"[a{i}]" for i in range(len(inputs))) +
                                 f"concat=n={len(inputs)}:v=0:a=1[out]")
                    total_duration = sum(float(t.get("duration") or 0) for t in album["tracks"])
                output_label = "out"
                if normalize and not normalize_after:
                    chain.append("[out]loudnorm=I=-14:TP=-1.0:LRA=11[normalized]")
                    output_label = "normalized"
                input_graph = command + ["-filter_complex", ";".join(chain), "-map", f"[{output_label}]"]
            if normalize and len(inputs) == 1:
                input_graph += ["-af", "loudnorm=I=-14:TP=-1.0:LRA=11"]
            input_graph += ["-ar", "44100"]
            report("Rendering continuous album master • sources remain unchanged")
            duration = max(.01, total_duration)
            if normalize_after:
                # FFmpeg 7 intermittently shortens a multi-input graph when
                # acrossfade and loudnorm run together. Normalize its
                # intermediate single-input render in a separate pass.
                with tempfile.TemporaryDirectory(prefix=".fusion-master-", dir=folder) as temp_dir:
                    intermediate = Path(temp_dir) / "continuous.wav"
                    jobs.export(intermediate, input_graph, _encoder("wav", 320), duration, cancel, report)
                    if cancel.is_set():
                        raise InterruptedError("Cancelled")
                    measurement_graph = FF.copy() + [
                        "-v", "info", "-i", str(intermediate),
                        "-af", "loudnorm=I=-14:TP=-1.0:LRA=11:print_format=json",
                        "-f", "null", "-",
                    ]
                    summary = jobs.run(measurement_graph, cancel, report, read_summary=True)
                    left, right = summary.rfind("{"), summary.rfind("}")
                    if left < 0 or right <= left:
                        raise ValueError("FFmpeg did not return loudness measurements.")
                    measurements = json.loads(summary[left:right + 1])
                    measured = {key: float(measurements[name]) for key, name in (
                        ("i", "input_i"), ("tp", "input_tp"),
                        ("lra", "input_lra"), ("threshold", "input_thresh"),
                    )}
                    if not all(math.isfinite(value) for value in measured.values()):
                        raise ValueError("The continuous master is too quiet to normalize safely.")
                    # Keep linear normalization eligible and preserve true-peak
                    # headroom. Dynamic loudnorm is unstable on short files in
                    # FFmpeg 7 and can shorten the output.
                    target_i = min(-14.0, measured["i"] - 1.0 - measured["tp"])
                    target_lra = max(11.0, measured["lra"])
                    linear = (
                        f"loudnorm=I={target_i:.3f}:TP=-1.0:LRA={target_lra:.3f}:"
                        f"measured_I={measured['i']:.6f}:measured_TP={measured['tp']:.6f}:"
                        f"measured_LRA={measured['lra']:.6f}:"
                        f"measured_thresh={measured['threshold']:.6f}:offset=0:linear=true"
                    )
                    normalized_graph = FF.copy() + [
                        "-i", str(intermediate), "-map", "0:a:0",
                        "-af", linear, "-ar", "44100",
                    ]
                    jobs.export(master, normalized_graph, _encoder(master_format, 320),
                                duration, cancel, report)
            else:
                jobs.export(master, input_graph, _encoder(master_format, 320), duration, cancel, report)
            if cancel.is_set():
                raise InterruptedError("Cancelled")
            made.append(master)
        if make_zip:
            archive = root / f"{folder.name}.zip"
            if archive.exists():
                raise ValueError(f"Output already exists: {archive.name}")
            made.append(archive)
            with zipfile.ZipFile(archive, "x", zipfile.ZIP_STORED) as zf:
                for path in made[:-1]:
                    if cancel.is_set():
                        raise InterruptedError("Cancelled")
                    arcname = str(Path(folder.name) / path.name)
                    with path.open("rb") as src, zf.open(arcname, "w") as dst:
                        while True:
                            if cancel.is_set():
                                raise InterruptedError("Cancelled")
                            chunk = src.read(1024 * 1024)
                            if not chunk:
                                break
                            dst.write(chunk)
        return [str(p) for p in made]
    except BaseException:
        for path in made:
            path.unlink(missing_ok=True)
        shutil.rmtree(folder, ignore_errors=True)
        raise


def export_album_files(album_data, destination, cancel, report, make_zip=False,
                       playlist=True, cue=False, continuous=False, normalize=False,
                       crossfade=0.0, master_format="wav"):
    with jobs.reserve_paths([destination]):
        return _export_album_files(album_data, destination, cancel, report, make_zip,
                                  playlist, cue, continuous, normalize, crossfade, master_format)


def _cue(value):
    return str(value).replace('"', "'").replace("\r", " ").replace("\n", " ")[:160]


def embedded_art_matches(path, expected_hash):
    """Verify a supported cover by extracting it again through Mutagen."""
    from mutagen import File
    from mutagen.flac import FLAC
    from mutagen.id3 import APIC
    from mutagen.mp4 import MP4
    audio = File(path, easy=False)
    if isinstance(audio, FLAC):
        payloads = [p.data for p in audio.pictures]
    elif isinstance(audio, MP4):
        payloads = list(audio.tags.get("covr", [])) if audio.tags else []
    elif audio and audio.tags:
        payloads = [frame.data for frame in audio.tags.getall("APIC")] if hasattr(audio.tags, "getall") else []
        if not payloads and "metadata_block_picture" in audio.tags:
            from mutagen.flac import Picture
            payloads = [Picture(base64.b64decode(item)).data for item in audio.tags["metadata_block_picture"]]
    else:
        payloads = []
    return any(hashlib.sha256(bytes(data)).hexdigest() == expected_hash for data in payloads)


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


def _render_album(folder, ext, rate, bitrate, album, artist, sections, clips,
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


def render_album(folder, ext, rate, bitrate, album, artist, sections, clips,
                 master, tracks, continuous, cancel, report):
    with jobs.reserve_paths([folder]):
        return _render_album(folder, ext, rate, bitrate, album, artist, sections,
                             clips, master, tracks, continuous, cancel, report)
