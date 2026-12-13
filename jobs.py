import os, subprocess as sp, tempfile, threading
from pathlib import Path
from engine import CACHE, fingerprint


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


def export(path, args, options, total, cancel, report):
    path = Path(path)
    if path.exists():
        raise ValueError("Choose an unused filename to protect existing media.")
    with tempfile.TemporaryDirectory(dir=path.parent) as d:
        temp = Path(d) / ("render" + path.suffix)
        run(args + ["-progress", "pipe:1", *options, str(temp)], cancel, report, total)
        if not cancel.is_set():
            os.link(temp, path)
    return []


def separate(path, mode, quality, cancel, report):
    repo = Path.home() / ".local/share/fusion-studio/models"
    exe = repo.parent / "venv/bin/demucs"
    from acquisition import STEMS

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
    target = CACHE / "stems" / fingerprint(path) / quality
    names = ["vocals", "drums", "bass", "other"]
    picks = {
        "Vocals": ["vocals"],
        "Instrumental": ["instrumental"],
        "Both": ["vocals", "instrumental"],
        "Four stems": names,
    }[mode]
    if not target.exists():
        if not exe.exists() or not (repo / "htdemucs.yaml").exists():
            raise ValueError(
                f"Open File → Optional tools to install Demucs, or configure it in {exe.parent.parent} and supply trusted htdemucs weights in {repo}. See README. Nothing downloaded."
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
            folder.rename(target)
    return [str(target / (n + ".wav")) for n in picks]
