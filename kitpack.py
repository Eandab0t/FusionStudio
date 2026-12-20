"""Small, safe ZIP format for portable Beat Lab sample kits."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import tempfile
import zipfile

MAX_ARRANGEMENT_BARS = 32

FORMAT = "fusion-studio-kit"
VERSION = 1
MAX_FILES = 256
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024
LANE_KEYS = {
    "name", "category", "color", "path", "start", "duration", "source_bpm",
    "loop_start", "loop_end", "source_start", "source_end", "tune", "volume", "pan", "attack", "decay",
    "cutoff", "delay", "reverb", "gate", "loop", "reverse", "fit", "warp",
    "choke", "voice",
}


def _relative(value):
    if not isinstance(value, str) or "\\" in value:
        raise ValueError("Kit sample paths must be relative POSIX paths.")
    path = PurePosixPath(value)
    if path.is_absolute() or not path.parts or any(p in ("", ".", "..") for p in path.parts):
        raise ValueError("Kit contains an unsafe sample path.")
    return path.as_posix()


def _lane(value, portable=True):
    if not isinstance(value, dict) or len(value) > len(LANE_KEYS):
        raise ValueError("Invalid pad definition.")
    result = {key: item for key, item in value.items() if key in LANE_KEYS}
    if "path" in result:
        if portable:
            result["path"] = _relative(result["path"])
        elif not isinstance(result["path"], str):
            raise ValueError("Invalid sample source path.")
    for key in ("name", "category", "color", "voice"):
        if key in result and (not isinstance(result[key], str) or len(result[key]) > 120):
            raise ValueError(f"Invalid pad {key}.")
    for key in ("start", "duration", "source_bpm", "loop_start", "loop_end", "source_start", "source_end", "tune",
                "volume", "pan", "attack", "decay", "cutoff", "delay", "reverb"):
        if key in result and (type(result[key]) not in (int, float) or not float("-inf") < result[key] < float("inf")):
            raise ValueError(f"Invalid pad {key}.")
    if result.get("start", 0) < 0 or result.get("duration", 0) < 0:
        raise ValueError("Invalid pad slice boundaries.")
    for key in ("gate", "loop", "reverse", "fit", "warp", "choke"):
        if key in result and type(result[key]) is not bool:
            raise ValueError(f"Invalid pad {key} setting.")
    return result


def _events(pattern):
    if not isinstance(pattern, dict) or not isinstance(pattern.get("events"), list) or len(pattern["events"]) > 4096:
        raise ValueError("Invalid kit pattern.")
    bpm, bars = pattern.get("bpm"), pattern.get("bars")
    if type(bpm) not in (int, float) or not 30 <= bpm <= 300 or type(bars) is not int or not 1 <= bars <= 16:
        raise ValueError("Kit pattern tempo or length is invalid.")
    events = []
    for event in pattern["events"]:
        if not isinstance(event, dict) or type(event.get("pad")) is not int or not 0 <= event["pad"] < 16 or type(event.get("step")) is not int or event["step"] < 0:
            raise ValueError("Kit pattern contains an invalid pad event.")
        if not 0 <= event["step"] < bars * 16:
            raise ValueError("Kit pattern event falls outside its bars.")
        velocity = event.get("velocity", 1.0)
        if type(velocity) not in (int, float) or not 0 <= velocity <= 1:
            raise ValueError("Kit pattern velocity must be between zero and one.")
        reverse = event.get("reverse", False)
        if type(reverse) is not bool:
            raise ValueError("Kit pattern reverse flag must be boolean.")
        normalized = {"pad": event["pad"], "step": event["step"],
                      "velocity": float(velocity)}
        event_bank = event.get("bank")
        if event_bank is not None:
            if not isinstance(event_bank, str) or event_bank not in tuple("ABCDE"):
                raise ValueError("Invalid event bank.")
            normalized["bank"] = event_bank
        if reverse:
            normalized["reverse"] = True
        events.append(normalized)
    name = pattern.get("name", "Pattern")
    if not isinstance(name, str) or len(name) > 120:
        raise ValueError("Invalid kit pattern name.")
    bank = pattern.get("bank", "A")
    if not isinstance(bank, str) or bank not in tuple("ABCDE"):
        raise ValueError("Invalid kit pattern bank.")
    normalized = {"name": name, "bpm": float(bpm), "bars": bars, "bank": bank, "events": events}
    slot = pattern.get("slot")
    if slot is not None:
        if not isinstance(slot, str) or slot not in tuple("ABCDEF"):
            raise ValueError("Invalid kit take slot.")
        normalized["slot"] = slot
    return normalized


def _song_arrangement(value, patterns):
    if value is None:
        return None
    if not isinstance(value, dict) or value.get("version") != 1:
        raise ValueError("Invalid kit song arrangement.")
    bars, tracks, blocks = value.get("bars"), value.get("tracks"), value.get("blocks")
    if (type(bars) is not int or not 1 <= bars <= MAX_ARRANGEMENT_BARS or
            not isinstance(tracks, list) or not 1 <= len(tracks) <= 8 or
            any(not isinstance(name, str) or not name.strip() or len(name) > 64 for name in tracks) or
            not isinstance(blocks, list) or len(blocks) > 1024):
        raise ValueError("Kit song arrangement exceeds safe limits.")
    available = {item.get("slot") for item in patterns if item.get("slot")}
    normalized, seen, occupied = [], set(), set()
    for block in blocks:
        if not isinstance(block, dict):
            raise ValueError("Kit arrangement has an invalid block.")
        ident, slot = block.get("id"), block.get("slot")
        track, start, length = block.get("track"), block.get("start_bar"), block.get("length_bars")
        if (not isinstance(ident, str) or not ident or ident in seen or slot not in available or
                type(track) is not int or not 0 <= track < len(tracks) or
                type(start) is not int or type(length) is not int or not 1 <= length <= 16 or
                start < 0 or start + length > bars):
            raise ValueError("Kit arrangement has an invalid take reference or block range.")
        for bar in range(start, start + length):
            key = (track, bar)
            if key in occupied:
                raise ValueError("Kit arrangement blocks overlap on one track.")
            occupied.add(key)
        seen.add(ident)
        normalized.append({"id": ident, "slot": slot, "track": track,
                           "start_bar": start, "length_bars": length})
    start, end = value.get("loop_start", 0), value.get("loop_end", bars)
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= bars:
        raise ValueError("Kit arrangement loop is outside the timeline.")
    return {"version": 1, "bars": bars, "tracks": tracks[:], "blocks": normalized,
            "loop_start": start, "loop_end": end}


def _zip_path(path, files):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError(f"Missing kit sample: {path.name}")
    if path.suffix.lower() not in (".wav", ".wave"):
        raise ValueError("Portable sample kits currently require WAV sources.")
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise ValueError("Kit sample exceeds the 64 MiB per-file limit.")
    with path.open("rb") as sample:
        digest = hashlib.file_digest(sample, "sha256").hexdigest()
    entry = files.get(digest)
    if entry is None:
        entry = (f"samples/{digest[:12]}-{path.name[:96]}", path)
        files[digest] = entry
    rel, _ = entry
    return rel


def export_kit(filename, metadata, banks, patterns=(), arrangement=None):
    """Write a portable kit; samples are stored once by content hash."""
    files, entries = {}, {}
    if not isinstance(banks, dict) or not 1 <= len(banks) <= 5:
        raise ValueError("A kit must contain one to five banks.")
    for bank, definition in banks.items():
        if not isinstance(bank, str) or bank not in tuple("ABCDE") or not isinstance(definition, dict):
            raise ValueError("Invalid kit bank.")
        pads = definition.get("pads", {})
        if not isinstance(pads, dict) or len(pads) > 16:
            raise ValueError("Each kit bank supports up to sixteen pads.")
        rows = {}
        for index, raw in pads.items():
            if str(index) not in {str(i) for i in range(16)}:
                raise ValueError("Invalid pad number.")
            lane = _lane(raw, portable=False)
            if "path" in lane:
                lane["path"] = _zip_path(lane["path"], files)
            rows[str(index)] = lane
        entries[bank] = {"name": str(definition.get("name", bank))[:120], "pads": rows}
    kit_patterns = [_events(p) for p in patterns]
    if len(kit_patterns) > 32:
        raise ValueError("A kit can include at most 32 starter patterns.")
    pattern_slots = [item["slot"] for item in kit_patterns if item.get("slot")]
    if len(set(pattern_slots)) != len(pattern_slots):
        raise ValueError("A kit cannot contain duplicate A–F take slots.")
    song = _song_arrangement(arrangement, kit_patterns)
    meta = {key: str(metadata.get(key, ""))[:500] for key in
            ("name", "creator", "description", "source_attribution", "license")}
    if not meta["name"]:
        raise ValueError("Kit name is required.")
    manifest = {"format": FORMAT, "version": VERSION, "kit": meta,
                "banks": entries, "patterns": kit_patterns}
    if song is not None:
        manifest["arrangement"] = song
    destination = Path(filename).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".tmp", delete=False) as f:
            temp = Path(f.name)
        with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as zf:
            zf.writestr("kit.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for digest, (rel, source) in files.items():
                zf.write(source, rel)
        os.replace(temp, destination)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
    return destination


def import_kit(filename, destination):
    """Validate an archive before writing only referenced samples to a cache."""
    destination = Path(destination).resolve()
    try:
        zf = zipfile.ZipFile(filename)
    except (OSError, zipfile.BadZipFile) as exc:
        raise ValueError("This is not a readable Fusion Studio kit archive.") from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_FILES:
            raise ValueError("Kit contains too many files.")
        by_name = {}
        total = 0
        for info in infos:
            name = _relative(info.filename)
            mode = info.external_attr >> 16
            if info.is_dir():
                continue
            if name in by_name or (mode & 0o170000) == 0o120000:
                raise ValueError("Kit contains duplicate or linked archive entries.")
            if info.file_size > MAX_FILE_BYTES or info.compress_size and info.file_size / info.compress_size > 200:
                raise ValueError("Kit file exceeds a safe size or compression ratio.")
            total += info.file_size
            if total > MAX_TOTAL_BYTES:
                raise ValueError("Kit exceeds the 256 MiB total size limit.")
            by_name[name] = info
        if "kit.json" not in by_name or by_name["kit.json"].file_size > 1_000_000:
            raise ValueError("Kit manifest is missing or too large.")
        try:
            manifest = json.loads(zf.read(by_name["kit.json"]))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError("Kit manifest is invalid JSON.") from exc
        if not isinstance(manifest, dict) or manifest.get("format") != FORMAT or manifest.get("version") != VERSION:
            raise ValueError("Unsupported Fusion Studio kit format.")
        metadata = manifest.get("kit")
        banks = manifest.get("banks")
        if not isinstance(metadata, dict) or not isinstance(metadata.get("name"), str) or not metadata["name"]:
            raise ValueError("Kit metadata is incomplete.")
        if not isinstance(banks, dict) or not 1 <= len(banks) <= 5:
            raise ValueError("Kit bank data is invalid.")
        referenced = {}
        for bank, definition in banks.items():
            if not isinstance(bank, str) or bank not in tuple("ABCDE") or not isinstance(definition, dict) or not isinstance(definition.get("pads"), dict) or len(definition["pads"]) > 16:
                raise ValueError("Invalid kit bank.")
            for index, raw in definition["pads"].items():
                if str(index) not in {str(i) for i in range(16)}:
                    raise ValueError("Invalid pad number.")
                lane = _lane(raw)
                if "path" in lane:
                    path = _relative(lane["path"])
                    if path not in by_name:
                        raise ValueError("Kit references a missing sample.")
                    referenced[path] = None
        patterns = manifest.get("patterns", [])
        if not isinstance(patterns, list) or len(patterns) > 32:
            raise ValueError("Kit patterns are invalid.")
        patterns = [_events(p) for p in patterns]
        pattern_slots = [item["slot"] for item in patterns if item.get("slot")]
        if len(set(pattern_slots)) != len(pattern_slots):
            raise ValueError("Kit contains duplicate A–F take slots.")
        arrangement = _song_arrangement(manifest.get("arrangement"), patterns)
        for rel, info in ((n, by_name[n]) for n in referenced):
            if not rel.lower().endswith((".wav", ".wave")):
                raise ValueError("Portable kit samples must be WAV files.")
            digest = hashlib.sha256()
            temp = None
            try:
                destination.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=destination, delete=False) as out:
                    temp = Path(out.name)
                    with zf.open(info) as src:
                        copied = 0
                        while chunk := src.read(1024 * 1024):
                            copied += len(chunk)
                            if copied > MAX_FILE_BYTES:
                                raise ValueError("Expanded sample exceeds the per-file size limit.")
                            digest.update(chunk)
                            out.write(chunk)
                with temp.open("rb") as check:
                    if check.read(4) != b"RIFF":
                        raise ValueError("Kit sample is not a WAV file.")
                    check.read(4)
                    if check.read(4) != b"WAVE":
                        raise ValueError("Kit sample is not a WAV file.")
                sha = digest.hexdigest()
                suffix = Path(rel).name[:96]
                saved = destination / f"{sha[:16]}-{suffix}"
                if saved.exists():
                    temp.unlink()
                else:
                    os.replace(temp, saved)
                referenced[rel] = str(saved)
            finally:
                if temp:
                    temp.unlink(missing_ok=True)
        loaded = {}
        for bank, definition in banks.items():
            rows = {}
            for index, raw in definition["pads"].items():
                lane = _lane(raw)
                if "path" in lane:
                    lane["path"] = referenced[lane["path"]]
                rows[str(index)] = lane
            loaded[bank] = {"name": str(definition.get("name", bank))[:120], "pads": rows}
        meta = {key: str(metadata.get(key, ""))[:500] for key in
                ("name", "creator", "description", "source_attribution", "license")}
        return {"kit": meta, "banks": loaded, "patterns": patterns,
                "arrangement": arrangement}
