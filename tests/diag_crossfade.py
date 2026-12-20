"""Diagnostic only (not part of the regular suite -- not named test*.py, not
registered in scripts/check.sh). Run directly as a separate CI workflow step
so its output survives even when scripts/check.sh's `set -e` stops the
regular suite at the first failing unittest.

Reproduces the exact continuous+crossfade+normalize FLAC export from
tests/test_album_studio.py::test_continuous_master_is_gapless_and_validated,
with full ffmpeg verbosity (engine.FF normally runs "-v error"), stream-level
ffprobe on both inputs and the output, and a side-by-side comparison with
"-filter_complex_threads 2" (engine.FF's own setting, chosen for low-power
Surface Pro 7 hardware) replaced by the ffmpeg default, to test whether that
thread cap is what's truncating output on this specific ffmpeg build.
"""
import subprocess as sp
import sys
import tempfile
from pathlib import Path

d = Path(tempfile.mkdtemp())
a = d / "a.wav"
b = d / "b.wav"
for path in (a, b):
    sp.check_call(["ffmpeg", "-nostdin", "-y", "-v", "error", "-f", "lavfi",
                   "-i", "sine=frequency=440:duration=1.1", "-ac", "2", str(path)])


def probe(path):
    out = sp.check_output(["ffprobe", "-v", "error", "-show_entries",
                            "stream=sample_rate,duration,nb_samples,codec_name:format=duration",
                            "-of", "default=nw=1", str(path)], text=True)
    return out.strip()


print("=== ffmpeg version ===")
print(sp.check_output(["ffmpeg", "-version"], text=True).splitlines()[0])
print("=== input a.wav ===")
print(probe(a))
print("=== input b.wav ===")
print(probe(b))


def build_cmd(threads_args):
    chain = (
        "[0:a:0]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a0];"
        "[1:a:0]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a1];"
        "[a0][a1]acrossfade=d=0.100:c1=qsin:c2=qsin[x1];"
        "[x1]anull[out];[out]loudnorm=I=-14:TP=-1.0:LRA=11[normalized]"
    )
    return (["ffmpeg", "-nostdin", "-y", "-v", "info"] + threads_args +
            ["-i", str(a), "-i", str(b), "-filter_complex", chain,
             "-map", "[normalized]", "-ar", "44100"])


for label, threads_args, out_name in (
    ("with -filter_complex_threads 2 (engine.FF's own setting)",
     ["-filter_complex_threads", "2"], "out-threads2.flac"),
    ("with ffmpeg's own default thread count (no override)",
     [], "out-default-threads.flac"),
    ("with -filter_complex_threads 1 (forced single-threaded)",
     ["-filter_complex_threads", "1"], "out-threads1.flac"),
):
    out = d / out_name
    cmd = build_cmd(threads_args) + [str(out)]
    print(f"\n=== run: {label} ===")
    print("command:", " ".join(cmd))
    result = sp.run(cmd, stdout=sp.PIPE, stderr=sp.STDOUT, text=True)
    print("exit code:", result.returncode)
    print("ffmpeg output (last 60 lines):")
    print("\n".join(result.stdout.splitlines()[-60:]))
    if out.is_file():
        print("output probe:")
        print(probe(out))
    else:
        print("output file was not created")

sys.exit(0)
