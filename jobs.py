import errno, shutil, struct
import os, subprocess as sp, tempfile, threading
from contextlib import contextmanager
from pathlib import Path
from engine import CACHE, fingerprint, uid


class BackgroundBudget:
    """One small process-wide budget shared by editor and media jobs."""
    def __init__(self, limit=2):
        self._condition = threading.Condition()
        self._limit = limit
        self._active = 0

    def set_limit(self, limit):
        with self._condition:
            self._limit = max(1, int(limit))
            self._condition.notify_all()

    @contextmanager
    def slot(self, cancel):
        with self._condition:
            while self._active >= self._limit:
                if cancel.wait(.1):
                    raise InterruptedError("Cancelled while waiting for a processing slot")
                self._condition.wait(.1)
            if cancel.is_set():
                raise InterruptedError("Cancelled")
            self._active += 1
        try:
            yield
        finally:
            with self._condition:
                self._active -= 1
                self._condition.notify_all()


BACKGROUND = BackgroundBudget()
_RESERVATION_LOCK = threading.Lock()
_RESERVATIONS = {}


@contextmanager
def reserve_paths(paths):
    """Prevent simultaneous jobs from publishing into the same file/folder."""
    owner = threading.get_ident()
    keys = {str(Path(path).expanduser().resolve()) for path in paths}
    with _RESERVATION_LOCK:
        conflict = next((key for key in keys if key in _RESERVATIONS and
                         _RESERVATIONS[key][0] != owner), None)
        if conflict:
            raise ValueError("Another background job is using this output. Choose another path or wait.")
        for key in keys:
            prior = _RESERVATIONS.get(key)
            _RESERVATIONS[key] = (owner, prior[1] + 1 if prior else 1)
    try:
        yield
    finally:
        with _RESERVATION_LOCK:
            for key in keys:
                prior = _RESERVATIONS.get(key)
                if prior and prior[0] == owner:
                    if prior[1] <= 1:
                        _RESERVATIONS.pop(key, None)
                    else:
                        _RESERVATIONS[key] = (owner, prior[1] - 1)


def run(cmd, cancel, report, seconds=0, read_summary=False):
    with tempfile.TemporaryFile() as err, sp.Popen(
        cmd, stdout=sp.PIPE, stderr=err, start_new_session=True
    ) as p:

        def watch():
            while p.poll() is None:
                if cancel.wait(0.15):
                    if p.poll() is None:
                        import signal

                        try:
                            os.killpg(p.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                    break

        threading.Thread(target=watch, daemon=True).start()
        for line in p.stdout:
            if seconds and line.startswith(b"out_time_us="):
                try:
                    report(
                        f"Progress  {min(100,int(int(line.split(b'=')[1])/(10000*seconds)))}%"
                    )
                except ValueError:
                    pass
        if p.wait():
            err.seek(0)
            raise ValueError(
                "Cancelled"
                if cancel.is_set()
                else err.read().decode(errors="replace")[-600:]
            )

        if read_summary:
            err.seek(max(0, err.tell() - 12000))
            return err.read().decode(errors="replace")


def mix_health(args, total, cancel, report):
    import re

    log = run(
        args + ["-progress", "pipe:1", "-f", "null", "-"],
        cancel,
        report,
        total,
        read_summary=True,
    )
    if cancel.is_set():
        raise ValueError("Cancelled")
    summary = log.rsplit("Summary:", 1)[-1]
    loudness = re.search(r"I:\s*(-?[0-9.]+) LUFS", summary)
    peak = re.search(r"Peak:\s*(-?[0-9.]+|-inf) dBFS", summary)
    if not loudness or not peak:
        raise ValueError("FFmpeg did not return a loudness and true-peak summary.")
    return float(loudness[1]), float(peak[1])


def _export_reserved(path, args, options, total, cancel, report):
    path = Path(path)
    if path.exists():
        raise ValueError("Choose an unused filename to protect existing media.")
    with tempfile.TemporaryDirectory(dir=path.parent) as d:
        temp = Path(d) / ("render" + path.suffix)
        run(args + ["-progress", "pipe:1", *options, str(temp)], cancel, report, total)
        if not cancel.is_set():
            try:
                os.link(temp, path)
            except OSError as exc:
                if exc.errno not in (errno.EPERM, errno.EOPNOTSUPP, errno.ENOSYS):
                    raise
                # Some removable and network filesystems do not support hard links.
                with temp.open("rb") as source:
                    destination = path.open("xb")
                    try:
                        with destination:
                            shutil.copyfileobj(source, destination)
                        if cancel.is_set():
                            path.unlink()
                    except BaseException:
                        path.unlink(missing_ok=True)
                        raise
    return []


def export(path, args, options, total, cancel, report):
    with reserve_paths([path]):
        return _export_reserved(path, args, options, total, cancel, report)


STEM_QUALITIES = ("Fast", "Balanced", "High")
STEM_NAMES = ("vocals", "drums", "bass", "other")
STEM_PICKS = {
    "Vocals": ("vocals",),
    "Instrumental": ("instrumental",),
    "Both": ("vocals", "instrumental"),
    "Four stems": STEM_NAMES,
}


def _separator_config():
    repo = Path.home() / ".local/share/fusion-studio/models"
    exe = repo.parent / "venv/bin/demucs"
    from acquisition import MODEL_NAME, STEMS

    managed = STEMS / "venv/bin/python"
    cmd = [str(exe)]
    if managed.is_file() and (STEMS / "models/htdemucs.yaml").is_file():
        repo = STEMS / "models"
        exe = managed
        # The pinned official checkpoint uses these legacy Python types.
        cmd = [
            str(managed),
            "-I",
            "-c",
            """
import fractions
import numpy
from numpy._core.multiarray import scalar
import torch
from demucs.htdemucs import HTDemucs
from demucs.separate import main
with torch.serialization.safe_globals([
    HTDemucs, fractions.Fraction, numpy.dtype,
    (scalar, "numpy.core.multiarray.scalar"), numpy.dtypes.Float64DType,
]):
    main()
""",
        ]
    config = repo / "htdemucs.yaml"
    model = fingerprint(config)[:16] if config.is_file() else ""
    weights = repo / MODEL_NAME
    if weights.is_file():
        model += "-" + fingerprint(weights)[:16]
    return repo, exe, cmd, model


def _stem_candidates(path, quality, model=None):
    if model is None:
        _, _, _, model = _separator_config()
    source_cache = CACHE / "stems" / fingerprint(path)
    target = source_cache / ("htdemucs-v1-" + model) / quality
    candidates = [target, *sorted(target.parent.glob(quality + "-repair-*"))]
    if not model:
        candidates += sorted(source_cache.glob(f"htdemucs-v1-*/{quality}"))
    return target, candidates


def _valid_stem(path):
    try:
        size = path.stat().st_size
        if size <= 44:
            return False
        with path.open("rb") as stream:
            header = stream.read(12)
            if len(header) != 12 or header[:4] != b"RIFF" or header[8:] != b"WAVE":
                return False
            fmt = None
            data_size = 0
            while stream.tell() + 8 <= min(size, 65536):
                chunk = stream.read(8)
                if len(chunk) != 8:
                    break
                kind, length = chunk[:4], struct.unpack("<I", chunk[4:])[0]
                if length > size - stream.tell():
                    return False
                if kind == b"fmt " and 16 <= length <= 64:
                    fmt = stream.read(length)
                elif kind == b"data":
                    data_size = length
                    break
                else:
                    stream.seek(length + (length & 1), 1)
            if not fmt or len(fmt) < 16 or not data_size:
                return False
            format_code, channels, rate, byte_rate, align, bits = struct.unpack("<HHIIHH", fmt[:16])
            return (
                format_code in (1, 3, 0xFFFE)
                and channels in (1, 2)
                and 8000 <= rate <= 384000
                and bits in (8, 16, 24, 32, 64)
                and align == channels * ((bits + 7) // 8)
                and byte_rate == rate * align
                and data_size >= align
            )
    except (OSError, struct.error, ValueError):
        return False


def _cached_outputs(candidates, outputs):
    """Return the single best matching cache directory and readable outputs."""
    best, present = None, {}
    for directory in candidates:
        found = {
            name: directory / (name + ".wav")
            for name in outputs
            if _valid_stem(directory / (name + ".wav"))
        }
        if len(found) > len(present):
            best, present = directory, found
        if len(found) == len(outputs):
            return directory, found
    return best, present


def stem_cache_status(path, mode):
    """Inspect source/model/quality-compatible outputs. Call from a worker thread."""
    outputs = STEM_PICKS[mode]
    result = {}
    _, _, _, model = _separator_config()
    for quality in STEM_QUALITIES:
        _, candidates = _stem_candidates(path, quality, model)
        _, found = _cached_outputs(candidates, outputs)
        result[quality] = "cached" if len(found) == len(outputs) else (
            "partial" if found else "none"
        )
    return result


def separate(path, mode, quality, cancel, report, reuse_cache=True):
    if quality not in STEM_QUALITIES or mode not in STEM_PICKS:
        raise ValueError("Unknown stem separation settings.")
    repo, exe, cmd, _ = _separator_config()
    target, candidates = _stem_candidates(path, quality, _)
    names = STEM_NAMES
    picks = STEM_PICKS[mode]
    _, cached = _cached_outputs(candidates, picks) if reuse_cache else (None, {})
    if cached and len(cached) == len(picks):
        report("Cached stems found — reused successfully.")
        return [str(cached[name]) for name in picks]
    if cached:
        report(f"Reusing {len(cached)} cached output(s); separating the missing result(s).")
    if not exe.exists() or not (repo / "htdemucs.yaml").exists():
        raise ValueError(
            f"Open File → Addons to install Demucs, or configure it in {exe.parent.parent} and supply trusted htdemucs weights in {repo}. See README. Nothing downloaded."
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as d:
        report("Separating on CPU • " + quality)
        run(
            [
                "env",
                "OMP_NUM_THREADS=2",
                "MKL_NUM_THREADS=2",
                *cmd,
                "--repo",
                str(repo),
                "-n",
                "htdemucs",
                "-d",
                "cpu",
                "--shifts",
                {"Fast": "0", "Balanced": "1", "High": "3"}[quality],
                "-o",
                d,
                str(path),
            ],
            cancel,
            report,
        )
        folder = next(Path(d).glob("htdemucs/*"))
        if not all((folder / (n + ".wav")).is_file() for n in names):
            raise ValueError("Incomplete stem output")
        from engine import FF

        run(
            FF
            + sum([["-i", str(folder / (n + ".wav"))] for n in names[1:]], [])
            + [
                "-filter_complex",
                "amix=inputs=3:normalize=0",
                "-c:a",
                "pcm_f32le",
                str(folder / "instrumental.wav"),
            ],
            cancel,
            report,
        )
        if target.exists():
            # Preserve any old paths used by projects. A repair gets a sibling.
            target = target.with_name(quality + "-repair-" + uid())
        folder.rename(target)
    return [str(cached[name] if name in cached else target / (name + ".wav")) for name in picks]
