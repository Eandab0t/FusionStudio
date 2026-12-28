"""Local file analysis and shared preview/export graph."""

import json, hashlib, os, subprocess as sp, tempfile, uuid, math
from pathlib import Path
from functools import lru_cache
import numpy as np

CACHE = Path.home() / ".cache/fusion-studio"
KEYS = "C C# D Eb E F F# G Ab A Bb B".split()
NOTES = [k + s for s in ("", "m") for k in KEYS]
# -filter_complex_threads 1 (not the ffmpeg default of one thread per CPU,
# and deliberately not 2): on ffmpeg 7.1.6 (Debian 13's CI container),
# -filter_complex_threads 2 truncates a multi-input acrossfade+loudnorm
# graph to roughly half its real length -- a confirmed ffmpeg filter-
# threading bug, not ours (see tests/diag_crossfade.py and
# tests/test_album_studio.py::test_continuous_master_is_gapless_and_validated,
# which caught it). Single-threaded filter execution sidesteps that bug and
# still keeps CPU use bounded and predictable on low-power/fanless hardware.
#
# -threads 1: the same test kept failing (same wrong duration, 0.921678s)
# even after the filter_complex fix and even with the two duplicate CI jobs
# serialized (confirmed non-concurrent via run timestamps), which rules out
# cross-job contention. -filter_complex_threads only bounds the filtergraph
# scheduler; ffmpeg still defaults decoder/encoder thread pools to "auto"
# (one thread per visible CPU) unless -threads is also set. Multi-threaded
# decode of the crossfading inputs is the remaining, still-threaded path
# feeding the same acrossfade+loudnorm graph, so it is the next suspect for
# the identical ffmpeg 7.1.6 truncation bug. Pinning it to 1 removes every
# ffmpeg-internal thread pool from this pipeline.
FF = ["ffmpeg", "-nostdin", "-v", "error", "-filter_complex_threads", "1", "-threads", "1"]
SAFE = [
    "-protocol_whitelist",
    "file,pipe",
    "-format_whitelist",
    "mp3,wav,flac,ogg,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,aac,avi,mpeg,mpegts",
]


diagnostic = None


def uid():
    return uuid.uuid4().hex


def atomic(path, data):
    path = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
            temporary = Path(f.name)
            json.dump(data, f, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


@lru_cache(maxsize=128)
def _content_hash(path, signature):
    with Path(path).open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if _signature(Path(path)) != signature:
        raise ValueError("Source changed during reading. Try again.")
    return digest


def _signature(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def fingerprint(p):
    path = Path(p).resolve()
    if not path.is_file():
        raise ValueError("Missing local audio file")
    return _content_hash(path, _signature(path))


def migrate_project(data):
    version = data.get("version")
    if version not in (1, 2):
        raise ValueError("Unsupported project version.")
    return {**data, "version": 2}


def _copy_backup(path, backup):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            output.write(path.read_bytes())
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, backup)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def save_project(path, data):
    path = Path(path)
    if path.is_file():
        try:
            old = json.loads(path.read_text())
        except (ValueError, UnicodeError):
            old = {}
        if old.get("version") == 1:
            backup = path.with_name(path.name + ".v1-backup")
            if not backup.exists():
                try:
                    os.link(path, backup)
                except FileExistsError:
                    pass
                except OSError:
                    _copy_backup(path, backup)
    atomic(path, data)


def rhythm(env):
    x = np.maximum(0, np.diff(env, prepend=0))
    if len(x) < 300 or x.max() < 1e-5:
        return 0, 0, 0
    x = np.maximum(x - x.mean(), 0)
    a = np.fft.rfft(x, n=len(x) * 2)
    ac = np.fft.irfft(abs(a) ** 2)
    ac /= max(ac[0], 1e-12)
    lags = np.arange(31, 87)
    score = ac[lags] + 0.4 * ac[lags * 2] + 0.25 * ac[lags * 3]
    i = lags[score.argmax()]
    if ac[i] < 0.08:
        return 0, 0, 0
    periods = []
    for k in range(1, min(32, len(x) // (2 * i) + 1)):
        center = round((np.median(periods) if periods else i) * k)
        j = center - 2 + ac[center - 2 : center + 3].argmax()
        if ac[j] > 0.08:
            periods.append(j / k)
    period = np.median(periods)
    bpm = round(6000 / period, 2)
    phase = np.rint(np.arange(len(x)) % period).astype(int) % round(period)
    offset = np.bincount(phase, weights=x).argmax() / 100
    return float(bpm), float(offset), round(float(ac[i]), 2)


ANALYSIS_LIMIT = 2 * 1024 ** 3


def prune_cache(limit=None):
    limit = ANALYSIS_LIMIT if limit is None else limit
    # Only analysis cache entries. Never evict projects or stems.
    entries = []
    for f in CACHE.glob("*.json"):
        digest = f.stem.removeprefix("analysis-v4-")
        if len(digest) != 64 or any(x not in "0123456789abcdef" for x in digest):
            continue
        try:
            stat = f.stat()
            entries.append((stat.st_mtime_ns, f, stat.st_size))
        except FileNotFoundError:
            continue
    for _, path, size in sorted(entries, reverse=True):
        limit -= size
        if limit < 0:
            path.unlink(missing_ok=True)


def camelot(key):
    if key not in NOTES:
        return "?"
    i = NOTES.index(key)
    return str(((7 * i + (7 if i < 12 else 4)) % 12) + 1) + ("B" if i < 12 else "A")


def transition(a, b, beats):
    """Place B while preserving A. Both pulse grids agree throughout the overlap."""
    tempo = a["bpm"] * a["speed"]
    if not tempo or not b["bpm"]:
        raise ValueError("Correct both source tempos first.")
    if "Reverse" in a["fx"] or "Reverse" in b["fx"]:
        raise ValueError(
            "Reverse changes beat phase. Use forward clips for beat matching."
        )
    step = 60 / tempo
    speed = number(tempo / b["bpm"], 0.05, 20)
    target = end(a) - beats * step
    base = anchor(a) - (b["offset"] - b["src"]) / speed
    start = base + round((target - base) / step) * step
    overlap = end(a) - start
    if start < a["start"] or overlap <= 0 or overlap > b["length"] / speed:
        raise ValueError("Use fewer beats or longer clips.")
    a["mix_out"] = overlap
    b.update(start=start, speed=speed, lock=True, sync=False, mix_in=overlap)
    return overlap


def harmony(a, b):
    left, right = camelot(a), camelot(b)
    if "?" in (left, right):
        return 1, "Key needs review"
    x, y = int(left[:-1]), int(right[:-1])
    if left == right or x == y or (left[-1] == right[-1] and (x - y) % 12 in (1, 11)):
        return 0, "Compatible Camelot keys"
    return 2, "Check key overlap"


def automix(tracks, bpm, beats, optimize=True, start=0, lanes=(0, 1)):
    """Return an editable arrangement and transition notes without changing inputs."""
    bpm = number(bpm, 30, 300)
    beats = int(number(beats, 1, 64))
    if not 2 <= len(tracks) <= 100 or len({m["path"] for m in tracks}) != len(tracks):
        raise ValueError("Select 2–100 different tracks.")
    for media in tracks:
        source = media["bpm"]
        if not source or media["confidence"] < 0.25:
            raise ValueError(
                f"Weak beat estimate for {media['title']}. Check the grid before mixing."
            )
        rate = bpm / source
        if not 0.85 <= rate <= 1.18:
            raise ValueError(
                f"{media['title']} needs a rate of {rate:.2f}×. Choose a closer tempo or omit it."
            )
        if media["duration"] / rate < max(2, (beats + 2) * 60 / bpm * 2):
            raise ValueError(
                f"{media['title']} is too short for this overlap. Reduce the beat count."
            )
    pending = list(tracks)
    order = [pending.pop(0)]
    while pending:
        previous = order[-1]
        index = (
            min(
                range(len(pending)),
                key=lambda i: (
                    harmony(previous["key"], pending[i]["key"])[0],
                    abs(math.log(pending[i]["bpm"] / previous["bpm"])),
                    i,
                ),
            )
            if optimize
            else 0
        )
        order.append(pending.pop(index))
    clips, notes = [], []
    for i, track in enumerate(order):
        c = clip(track, lanes[i % 2], start)
        c["speed"] = bpm / track["bpm"]
        reason = "Opening track"
        if clips:
            overlap = transition(clips[-1], c, beats)
            _, label = harmony(order[i - 1]["key"], track["key"])
            reason = f"{label} · {overlap:.2f} s overlap"
        clips.append(c)
        notes.append(reason)
    if end(clips[-1]) > 86400:
        raise ValueError("This arrangement exceeds the 24-hour timeline.")
    return clips, notes


def analyze(file, force=False, cancel=None):
    p = str(Path(file).resolve())
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / ("analysis-v4-" + fingerprint(p) + ".json")
    recorder = diagnostic
    if dest.exists() and not force:
        try:
            data = json.loads(dest.read_text())
            if not {"bpm", "offset", "key", "duration", "confidence", "artist", "peaks"} <= data.keys():
                raise ValueError("Incomplete analysis cache")
            # Older cache entries remain valid; their key estimate predates this heuristic.
            data.setdefault("key_confidence", None)
            data.update(path=p, title=data.get("tag_title") or Path(p).stem)
            try:
                os.utime(dest, None)
            except OSError:
                pass
            if recorder is not None:
                recorder.count("analysis_cache_hits")
            return data
        except (OSError, ValueError, AttributeError):
            pass
    if recorder is not None:
        recorder.count("analysis_cache_misses")
    info = json.loads(
        sp.check_output(
            ["ffprobe", "-v", "error", *SAFE, "-show_format", "-of", "json", p]
        )
    )["format"]
    tags = {k.lower(): v for k, v in info.get("tags", {}).items()}
    window = np.hanning(4096)
    env = []
    chroma = np.zeros(12)
    samples = 0
    f = np.fft.rfftfreq(4096, 1 / 12000)
    mask = (f >= 55) & (f <= 2000)
    bins = np.rint(69 + 12 * np.log2(f[mask] / 440)).astype(int) % 12
    with sp.Popen(
        FF + SAFE + ["-i", p, "-vn", "-ac", "1", "-ar", "12000", "-f", "f32le", "-"],
        stdout=sp.PIPE,
    ) as proc:
        while raw := proc.stdout.read(4 * 120 * 1024):
            if cancel is not None and cancel.is_set():
                proc.terminate()
                raise InterruptedError("Analysis cancelled")
            y = np.frombuffer(raw, "<f4")
            samples += len(y)
            env.extend(np.abs(y[: len(y) // 120 * 120].reshape(-1, 120)).max(axis=1))
            for j in range(0, len(y) - 4095, 8192):
                power = abs(np.fft.rfft(y[j : j + 4096] * window))[mask] ** 2
                chroma += np.bincount(bins, weights=power, minlength=12) / max(
                    1e-7, power.sum()
                )
        if proc.wait() or not samples:
            raise ValueError("Cannot decode audio")
    bpm, offset, confidence = rhythm(env)
    profiles = [
        [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88],
        [6.33, 2.68, 3.52, 5.38, 2.6, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17],
    ]
    scores = (
        [np.corrcoef(chroma, np.roll(t, i))[0, 1] for t in profiles for i in range(12)]
        if chroma.std() > 1e-6 and np.count_nonzero(chroma > chroma.max() * 0.06) >= 3
        else []
    )
    key = NOTES[np.argmax(scores)] if scores and max(scores) > 0.45 else "?"
    key_confidence = None
    if key != "?":
        ranked = sorted(scores, reverse=True)
        # A bounded template-separation heuristic, not a calibrated probability.
        key_confidence = round(max(0.0, min(1.0, (ranked[0] - ranked[1]) / 0.2)), 2)
    peaks = (
        np.maximum.reduceat(np.asarray(env), np.arange(0, len(env), 4)).tolist()
        if env
        else [0]
    )
    data = dict(
        path=p,
        title=tags.get("title") or Path(p).stem,
        tag_title=tags.get("title"),
        artist=tags.get("artist", ""),
        duration=samples / 12000,
        bpm=bpm,
        offset=offset,
        confidence=confidence,
        key=key,
        key_confidence=key_confidence,
        peaks=peaks,
    )
    try:
        atomic(dest, data)
        prune_cache()
    except OSError:
        pass  # Analysis stays usable when its disposable cache cannot be written.
    return data


def quick_transition_out(d, fx, tail=2.0):
    """Pure logic for the one-click 'Echo-out' transition: echo + fade +
    low-pass sweep over a clip's last `tail` seconds (clamped to half the
    clip). Returns (new_fx, gain_points, tone_points); callers own the edit."""
    if d <= 0:
        raise ValueError("Clip is too short for a transition.")
    tail = min(tail, d / 2)
    frac = round(1 - tail / d, 5)
    new_fx = list(fx)
    if "Echo" not in new_fx:
        new_fx.append("Echo")
    gain_points = sorted({0.0: 1.0, frac: 1.0, 1.0: 0.0}.items())
    tone_points = sorted({0.0: 0.0, frac: 0.0, 1.0: 1.0}.items())
    return new_fx, gain_points, tone_points


def has_clip_automation(points):
    """True if `points` (a clip's gain_points or tone_points list) holds a
    real automation curve worth preserving -- more than one breakpoint
    with more than one distinct value -- as opposed to the default empty
    state or a flat line with nothing to lose. Used to decide whether
    Quick Transition needs to confirm before replacing a clip's envelope."""
    if not points or len(points) <= 1:
        return False
    values = {round(v, 6) for _, v in points}
    return len(values) > 1


def loudness_gain_offset(measured_lufs, target=-14.0, limit=12.0):
    """dB to add to a clip's static gain to move it toward `target` LUFS,
    clamped to +/-`limit` dB so one bad measurement can't silence or clip a
    track outright."""
    return max(-limit, min(limit, target - measured_lufs))


def level_match_gain(current_gain, measured_lufs, measured_peak,
                      target=-14.0, max_correction=12.0,
                      peak_ceiling=-1.0, gain_range=(-60.0, 18.0)):
    """Pure helper for one-click level matching: returns the final clip
    gain to apply, plus enough detail to report the result honestly
    instead of claiming a guarantee this function cannot make.

    `measured_lufs`/`measured_peak` (dBTP, true peak) are the source
    track's own measurement at 0 dB gain with no fx chain applied -- the
    same baseline measure_loudness_args() always measures via clip(m, 0).
    So a total clip gain of G dB predicts a true peak of
    `measured_peak + G` dBTP, for a clip whose fx chain does not itself
    change peak level (this helper does not know about fx and makes no
    claim about one that does).

    The raw correction (target - measured_lufs) is clamped to
    +/-max_correction dB via loudness_gain_offset(), then ADDED to
    current_gain -- never substituted for it -- so an existing manual
    gain (or an earlier level-match click) is respected, not discarded.

    If that would push the predicted true peak past `peak_ceiling`
    (default -1 dBTP, a conventional conservative safety margin below
    0 dBTP), gain is pulled back just enough to respect the ceiling,
    which may mean the clip falls short of `target` LUFS -- in which
    case `peak_limited` is True and `predicted_lufs` reports where it
    actually lands, honestly, rather than claiming normalization.

    Returns a dict:
        gain            -- final clip gain in dB, clamped to gain_range
        predicted_lufs  -- integrated loudness this gain is expected to produce
        predicted_peak  -- predicted true peak (dBTP) at this gain
        peak_limited    -- True if peak_ceiling (not the LUFS target) decided the gain
        headroom        -- dB of true-peak headroom below peak_ceiling at this gain (can be <0
                            only if gain_range clamping overrode the peak cap)
    """
    correction = loudness_gain_offset(measured_lufs, target, max_correction)
    gain = current_gain + correction

    predicted_peak = measured_peak + gain
    peak_limited = predicted_peak > peak_ceiling
    if peak_limited:
        gain -= predicted_peak - peak_ceiling

    low, high = gain_range
    gain = max(low, min(high, gain))
    # Recompute predictions from the gain actually being applied (which may
    # have been pulled back further by the range clamp), so the numbers
    # reported to the user are never out of sync with what was applied.
    predicted_peak = measured_peak + gain
    predicted_lufs = measured_lufs + (gain - current_gain)

    return {
        "gain": round(gain, 1),
        "predicted_lufs": round(predicted_lufs, 1),
        "predicted_peak": round(predicted_peak, 1),
        "peak_limited": peak_limited,
        "headroom": round(peak_ceiling - predicted_peak, 1),
    }


def measure_loudness_args(m):
    """Build the ffmpeg args to measure one analyzed track's integrated
    loudness (LUFS) and true peak, full length, via the same ebur128 graph
    Mix Health already uses for a whole arrangement. Run with
    jobs.mix_health(args, m["duration"], cancel, report) -> (lufs, peak)."""
    c = clip(m, 0)
    return graph([c], 0, stop=m["duration"], measure=True, offline=True)


def clip(m, lane, start=0):
    result = dict(
        id=uid(),
        path=m["path"],
        lane=lane,
        start=start,
        src=0,
        length=m["duration"],
        bpm=m["bpm"],
        offset=m["offset"],
        key=m["key"],
        speed=1,
        pitch=0,
        gain=0,
        fx=[],
        sync=False,
        lock=True,
    )
    beat_map = m.get("beat_map") or legacy_beat_map(
        m.get("duration", 0), m.get("bpm", 0), m.get("offset", 0),
        m.get("confidence", 0),
    )
    if beat_map:
        result["beat_map"] = validate_beat_map(beat_map, m.get("duration"))
    return result


def validate_beat_map(anchors, duration=None):
    """Validate source-time/beat anchors used for grid display and editing."""
    if not isinstance(anchors, (list, tuple)) or not 2 <= len(anchors) <= 4096:
        raise ValueError("A beat map needs 2–4096 anchors.")
    limit = min(86400, float(duration)) if duration is not None else 86400
    result = []
    for point in anchors:
        if not isinstance(point, dict):
            raise ValueError("Beat-map anchors must be objects.")
        try:
            source_time = float(point["source_time"])
            beat = float(point["beat"])
            confidence = float(point.get("confidence", 0))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Beat-map anchor is incomplete.") from exc
        if (not all(map(math.isfinite, (source_time, beat, confidence)))
                or not 0 <= source_time <= limit or abs(beat) > 1e7
                or not 0 <= confidence <= 1):
            raise ValueError("Beat-map anchor is outside its valid range.")
        result.append({"source_time": source_time, "beat": beat,
                       "confidence": confidence})
    if any(a["source_time"] >= b["source_time"] or a["beat"] >= b["beat"]
           for a, b in zip(result, result[1:])):
        raise ValueError("Beat-map source times and beat positions must increase.")
    return result


def legacy_beat_map(duration, bpm, offset, confidence=0):
    """Represent a legacy constant-BPM/offset grid as endpoint anchors."""
    duration = float(duration or 0)
    bpm = float(bpm or 0)
    offset = float(offset or 0)
    if (not all(map(math.isfinite, (duration, bpm, offset))) or duration <= 0
            or bpm <= 0 or duration > 86400):
        return []
    return validate_beat_map([
        {"source_time": 0, "beat": -offset * bpm / 60, "confidence": confidence},
        {"source_time": duration, "beat": (duration - offset) * bpm / 60,
         "confidence": confidence},
    ], duration)


def beat_at(anchors, source_time):
    """Interpolate/extrapolate musical beat position at a source time."""
    points = validate_beat_map(anchors)
    times = [p["source_time"] for p in points]
    i = min(max(0, int(np.searchsorted(times, source_time, side="right")) - 1), len(points)-2)
    a, b = points[i:i+2]
    return a["beat"] + (source_time-a["source_time"]) * (b["beat"]-a["beat"]) / (b["source_time"]-a["source_time"])


def source_at_beat(anchors, beat):
    """Invert a strictly increasing beat map to source time."""
    points = validate_beat_map(anchors)
    beats = [p["beat"] for p in points]
    i = min(max(0, int(np.searchsorted(beats, beat, side="right")) - 1), len(points)-2)
    a, b = points[i:i+2]
    return a["source_time"] + (beat-a["beat"]) * (b["source_time"]-a["source_time"]) / (b["beat"]-a["beat"])


def duration(c):
    return c["length"] / c["speed"]


def end(c):
    return c["start"] + duration(c)


def envelope(clip, key="gain_points"):
    points = clip.get(key, [])
    if len(points) > 32:
        raise ValueError("Use at most 32 gain keyframes.")
    points = [(number(x, 0, 1), number(y, 0, 1)) for x, y in points]
    if any(a[0] >= b[0] for a, b in zip(points, points[1:])):
        raise ValueError("Keyframes must have distinct, ordered positions.")
    return points


def envelope_level(points, position, hold=False):
    if not points:
        return 1.0
    if hold:
        return next(
            (level for x, level in reversed(points) if x <= position), points[0][1]
        )
    return float(np.interp(position, *zip(*points)))


def partition_envelope(points, position, hold=False):
    level = envelope_level(points, position, hold)
    left = [[x / position, y] for x, y in points if x < position]
    right = [[(x - position) / (1 - position), y] for x, y in points if x > position]
    if not left or left[-1][1] != level:
        left.append([1, level])
    if not right or right[0][1] != level:
        right.insert(0, [0, level])
    return left, right


def split(c, t):
    import copy

    if not c["start"] + 0.01 < t < end(c) - 0.01:
        raise ValueError("Seek inside the selected clip first.")
    b = copy.deepcopy(c)
    n = (t - c["start"]) * c["speed"]
    b.update(id=uid(), start=t, length=c["length"] - n)
    for key in ("gain_points", "tone_points"):
        points = envelope(c, key)
        if points:
            c[key], b[key] = partition_envelope(
                points, n / c["length"], key == "gain_points" and c.get("gain_mode") == "Hold"
            )
    if c.get("sample"):
        b["sample_phase"] = (c.get("sample_phase", 0) + n) % c["sample"]
    elif "Reverse" in c["fx"]:
        c["src"] += b["length"]
    else:
        b["src"] += n
    c["length"] = n
    c.pop("mix_out", None)
    b.pop("mix_in", None)
    return b


def anchor(c):
    return c["start"] + (c["offset"] - c["src"]) / c["speed"]


def align(c, bpm, origin, bars=1):
    step = 60 / bpm * bars
    delta = anchor(c) - origin
    pos = c["start"] + round(delta / step) * step - delta
    c["start"] = max(0, pos + step if pos < -0.000001 else pos)


def sync(c, bpm, origin):
    if not c["bpm"]:
        raise ValueError("No steady pulse. Set source BPM or use Tap first.")
    c.update(speed=bpm / c["bpm"], sync=True)
    align(c, bpm, origin)


FX = {
    "Bass +": "bass=g=6",
    "Bass −": "bass=g=-6",
    "Treble +": "treble=g=5",
    "Clarity": "equalizer=f=3000:t=q:w=1:g=4",
    "Low pass": "lowpass=f=3500",
    "High pass": "highpass=f=220",
    "Underwater": "lowpass=f=520:p=2",
    "Radio": "highpass=f=400,lowpass=f=3000",
    "Room": "aecho=0.85:0.8:19|37|61|83:0.28|0.22|0.17|0.12",
    "Echo": "aecho=0.8:0.8:320:0.45",
    "Distort": "volume=15dB,asoftclip=type=atan",
    "Saturate": "volume=5dB,asoftclip=type=tanh",
    "Compress": "acompressor=threshold=0.1:ratio=4:makeup=1.4",
    "Level": "dynaudnorm=f=100:g=5",
    "Reverse": "areverse",
    "Fade in": "afade=t=in:d={fade}",
    "Fade out": "afade=t=out:st={out}:d={fade}",
}


def number(x, low, high):
    x = float(x)
    if not low <= x <= high:
        raise ValueError("Setting outside supported range")
    return x


def automation_expression(points, duration, hold=False):
    expression = str(points[-1][1])
    for (x, level), (next_x, next_level) in reversed(list(zip(points, points[1:]))):
        begin, finish = x * duration, next_x * duration
        if hold:
            value = str(level)
        else:
            value = f"({level}+({next_level-level})*(t-{begin})/{finish-begin})"
        expression = f"if(lt(t,{begin}),{level},if(lt(t,{finish}),{value},{expression}))"
    return expression


def graph(
    clips, master=0, seek=0, stop=None, rate=44100, measure=False,
    offline=False, preview_quality="Balanced",
):
    args = FF.copy()
    parts = []
    labels = ""
    inputs = 0
    if rate not in (44100, 48000):
        raise ValueError("Invalid rate")
    # Preview quality changes only the processing rate/quality of the live graph.
    # FFmpeg still resamples to `rate` at the output; offline export never reads
    # this preference and retains the existing high-quality Rubber Band options.
    if offline:
        process_rate, preview_pitchq, preview_channels = rate, "speed", "apart"
    else:
        profiles = {
            "Low": (22050, "speed", "apart"),
            "Balanced": (rate, "speed", "apart"),
            "High": (rate, "quality", "together"),
        }
        try:
            process_rate, preview_pitchq, preview_channels = profiles[preview_quality]
        except (KeyError, TypeError):
            raise ValueError("Invalid preview quality")
    for i, c in enumerate(clips):
        src = number(c["src"], 0, 86400)
        size = number(c["length"], 0.001, 86400)
        start = number(c["start"], 0, 86400)
        speed = number(c["speed"], 0.05, 20)
        pitch = 2 ** (number(c["pitch"], -24, 24) / 12) * (1 if c["lock"] else speed)
        d = size / speed
        sample = number(c.get("sample", 0), 0, 30)
        phase = number(c.get("sample_phase", 0), 0, 30) / speed
        points = envelope(c)
        tone = envelope(c, "tone_points")
        edge = min(d/2, number(c.get("declick", 0), 0, .05))
        skip = max(0, seek - start)
        if start + d <= seek or (stop is not None and start >= stop):
            continue
        if (
            seek > start
            and not c["fx"]
            and not sample
            and not points
            and not tone
            and not edge
            and speed == 1
            and pitch == 1
            and not (c.get("mix_in") or c.get("mix_out"))
        ):
            src += seek - start
            size -= seek - start
            d = size
            start = seek
            skip = 0
        idx = inputs
        inputs += 1
        args += SAFE + [
            "-ss",
            str(src),
            "-t",
            str(sample or size),
            "-i",
            str(Path(c["path"]).resolve()),
        ]
        chain = [
            f"aformat=sample_fmts=fltp:sample_rates={process_rate}:channel_layouts=stereo",
            "asetpts=PTS-STARTPTS",
        ]
        period = sample / speed if sample else d
        frames = max(1, round(period * process_rate))
        if speed != 1 or pitch != 1 or sample:
            if speed != 1 or pitch != 1:
                quality = (
                    ":channels=together:pitchq=quality" if offline else
                    f":channels={preview_channels}:pitchq={preview_pitchq}"
                )
                chain.append(f"rubberband=tempo={speed}:pitch={pitch}{quality}")
            chain.append(f"apad=whole_len={frames}")
        if sample:
            if frames > 30 * process_rate:
                raise ValueError("The stretched repeat must be 30 seconds or shorter.")
            phase_frames = round(phase * process_rate) % frames
            if not (c["fx"] or points or tone or edge or c.get("mix_in") or c.get("mix_out")):
                skipped_frames = round(skip * process_rate)
                phase_frames = (phase_frames + skipped_frames) % frames
                d -= skip
                start += skip
                skip = 0
            chain.append(f"atrim=end_sample={frames}")
            if "Reverse" in c["fx"]:
                chain.append("areverse")
            chain += [
                f"aloop=loop=-1:size={frames}",
                f"atrim=start_sample={phase_frames}:end_sample={phase_frames + round(d * process_rate)}",
                "asetpts=N/SR/TB",
            ]
        if points:
            expression = automation_expression(points, d, c.get("gain_mode") == "Hold")
            chain += ["asetnsamples=n=256:p=0", f"volume='{expression}':eval=frame"]
        source_label = f"[{idx}:a]"
        if tone:
            expression = automation_expression(tone, d)
            parts.append(source_label + ",".join(chain + ["asetnsamples=n=256:p=0", "asplit=2"])
                         + f"[dry{i}][wet{i}]")
            parts.extend([
                f"[dry{i}]volume='1-({expression})':eval=frame[drymix{i}]",
                f"[wet{i}]lowpass=f=900:p=2,volume='{expression}':eval=frame[wetmix{i}]",
                f"[drymix{i}][wetmix{i}]amix=inputs=2:normalize=0[tone{i}]",
            ])
            source_label = f"[tone{i}]"
            chain = []
        chain += [
            FX[k].format(
                fade=min(d / 2, number(c.get("fade", 1), 0.01, 30)),
                out=d - min(d / 2, number(c.get("fade", 1), 0.01, 30)),
            )
            for k in c["fx"]
            if not (sample and k == "Reverse")
        ]
        for side in ("in", "out"):
            fade = min(d, number(c.get("mix_" + side, 0), 0, 86400))
            if fade:
                begin = 0 if side == "in" else d - fade
                chain.append(f"afade=t={side}:st={begin}:d={fade}:curve=qsin")
        if edge:
            if not c.get("mix_in"):
                chain.append(f"afade=t=in:d={edge}")
            if not c.get("mix_out"):
                chain.append(f"afade=t=out:st={d-edge}:d={edge}")
        chain += [
            f"atrim=start_sample={round(skip*process_rate)}:end_sample={round(d*process_rate)}",
            "asetpts=PTS-STARTPTS",
            f"volume={number(c['gain'],-80,24)}dB",
            f"adelay={round(max(0,start-seek)*process_rate)}S:all=1",
        ]
        parts.append(source_label + ",".join(chain) + f"[c{i}]")
        labels += f"[c{i}]"
    if not parts:
        raise ValueError("No audible clips here. Rewind or check mute and solo.")
    meter = ""
    if measure:
        if stop is not None:
            meter = f",atrim=duration={number(stop-seek,.001,86400)}"
        meter += ",ebur128=peak=true:framelog=verbose"
    if measure:
        args[args.index("-v") + 1] = "info"
    parts.append(
        labels
        + f"amix=inputs={inputs}:normalize=0,volume={number(master,-80,12)}dB,alimiter=limit={0.76 if offline else 0.96}:level=0:latency=1{meter}[out]"
    )
    args += ["-filter_complex", ";".join(parts), "-map", "[out]", "-ar", str(rate)]
    if stop is not None:
        args += ["-t", str(number(stop - seek, 0.001, 86400))]
    return args
