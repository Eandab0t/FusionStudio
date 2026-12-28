"""Standalone CI diagnostic: is the acrossfade+loudnorm export genuinely
non-deterministic for the *exact same* ffmpeg command/inputs run repeatedly
in the same container, independent of our test harness and Python wrapper?

test_continuous_master_is_gapless_and_validated has now failed with the
*identical* wrong duration (0.921678s, expected 2.1s) across three different
fix attempts (-filter_complex_threads 2->1, confirmed-serialized CI jobs,
-threads 1 added). That rules out: ffmpeg's filter-graph thread count,
cross-job contention, and ffmpeg's decoder/encoder thread pools. This script
removes our own process (jobs.py's Popen/progress-reading loop, unittest
test ordering, any module-level cache in engine.py/album_tools.py) from the
picture entirely and just shells out to ffmpeg directly, back to back, with
nothing else running, to see whether ffmpeg itself is the non-deterministic
part given byte-identical inputs and command.

Not part of scripts/check.sh (run as a separate CI step) so a failure here
does not hide the real suite's output, and so this keeps running even if
the real suite's crossfade test has already failed in the same job.
"""
import subprocess as sp
import sys
import tempfile
from pathlib import Path


def ffprobe_duration(path):
    out = sp.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)], text=True)
    return float(out)


def make_sine(path, duration):
    sp.check_call(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                   f"sine=frequency=440:duration={duration}", "-ac", "2", str(path)])


def run_once(tmp, a, b, index):
    out = tmp / f"out{index}.flac"
    intermediate = tmp / f"pre-normalized{index}.wav"
    command = [
        "ffmpeg", "-nostdin", "-v", "error", "-y",
        "-filter_complex_threads", "1", "-threads", "1",
        "-i", str(a), "-i", str(b),
        "-filter_complex",
        "[0:a:0]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a0];"
        "[1:a:0]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a1];"
        "[a0][a1]acrossfade=d=0.100:c1=qsin:c2=qsin[x1];[x1]anull[out]",
        "-map", "[out]", "-ar", "44100", str(intermediate),
    ]
    sp.check_call(command)
    measurement = sp.check_output([
        "ffmpeg", "-nostdin", "-v", "info", "-threads", "1",
        "-i", str(intermediate), "-af",
        "loudnorm=I=-14:TP=-1.0:LRA=11:print_format=json", "-f", "null", "-",
    ], stderr=sp.STDOUT, text=True)
    stats = json.loads(measurement[measurement.rfind("{"):measurement.rfind("}") + 1])
    input_i, input_tp = float(stats["input_i"]), float(stats["input_tp"])
    input_lra, threshold = float(stats["input_lra"]), float(stats["input_thresh"])
    target_i = min(-14.0, input_i - 1.0 - input_tp)
    target_lra = max(11.0, input_lra)
    linear = (f"loudnorm=I={target_i:.3f}:TP=-1.0:LRA={target_lra:.3f}:"
              f"measured_I={input_i:.6f}:measured_TP={input_tp:.6f}:"
              f"measured_LRA={input_lra:.6f}:measured_thresh={threshold:.6f}:"
              "offset=0:linear=true")
    sp.check_call([
        "ffmpeg", "-nostdin", "-v", "error", "-y", "-threads", "1",
        "-i", str(intermediate), "-map", "0:a:0", "-af", linear,
        "-ar", "44100", str(out),
    ])
    return ffprobe_duration(out)


def main():
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        a, b = tmp / "a.wav", tmp / "b.wav"
        make_sine(a, 1.1)
        make_sine(b, 1.1)
        durations = [run_once(tmp, a, b, i) for i in range(8)]
    print("durations:", durations)
    bad = [x for x in durations if abs(x - 2.1) > .08]
    if bad:
        print(f"NON-DETERMINISTIC OR BROKEN: {len(bad)}/{len(durations)} runs "
              f"deviated from 2.1s (expected), bad values: {bad}")
        sys.exit(1)
    print(f"All {len(durations)} runs landed within .08s of 2.1s -- ffmpeg itself "
          f"is NOT the source of the intermittent failure under this exact command.")


if __name__ == "__main__":
    main()
