"""Compare decoder and graph thread limits on identical unpaced preview audio."""
import hashlib
from pathlib import Path
import resource
import subprocess
import tempfile
import time
import wave
from statistics import median

import numpy as np
from engine import clip, graph

RATE = 44100
SECONDS = 12


def benchmark(folder):
    clips = []
    t = np.arange(SECONDS * RATE) / RATE
    for i in range(8):
        path = folder / f"source-{i}.wav"
        source = .14 * np.sin(2 * np.pi * (220 + i * 42) * t)
        source *= .35 + .65 * np.exp(-12 * (t % .5))
        with wave.open(str(path), "wb") as sound:
            sound.setparams((1, 2, RATE, 0, "NONE", ""))
            sound.writeframes((source * 32767).astype("<i2").tobytes())
        item = clip(dict(path=str(path), duration=SECONDS, bpm=120, offset=0, key="Am"), i)
        item.update(gain=-7, fx=["High pass", "Clarity"], speed=1 if i % 2 else 1.04)
        clips.append(item)
    for count in (2, 8):
        reference = None
        for limit in (None, 1, 2):
            samples = []
            for _ in range(4):
                args = graph(clips[:count], stop=11)
                if limit:
                    args[args.index("-filter_complex_threads") + 1] = str(limit)
                    for index in reversed([i for i, arg in enumerate(args) if arg == "-i"]):
                        args[index:index] = ["-threads", str(limit)]
                before = resource.getrusage(resource.RUSAGE_CHILDREN)
                start = time.perf_counter()
                pcm = subprocess.check_output(args + ["-f", "s16le", "-"])
                after = resource.getrusage(resource.RUSAGE_CHILDREN)
                samples.append((time.perf_counter() - start,
                                after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime))
                digest = hashlib.sha256(pcm).digest()
                if reference is None:
                    reference = digest
                assert len(pcm) == 11 * RATE * 4 and digest == reference
            print(count, limit or "baseline", *(round(median(v), 3) for v in zip(*samples)), flush=True)

        if count == 8:
            frozen = folder / "frozen-preview.wav"
            start = time.perf_counter()
            subprocess.run(graph(clips[:count], stop=11) + ["-c:a", "pcm_s16le", str(frozen)], check=True)
            render_time = time.perf_counter()-start
            times = []
            for _ in range(4):
                start = time.perf_counter()
                pcm = subprocess.check_output(
                    ["ffmpeg", "-v", "error", "-i", str(frozen), "-f", "s16le", "-"])
                times.append(time.perf_counter()-start)
                assert hashlib.sha256(pcm).digest() == reference
            print("frozen write / reuse seconds", round(render_time, 3), round(median(times), 3), flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        benchmark(Path(directory))
