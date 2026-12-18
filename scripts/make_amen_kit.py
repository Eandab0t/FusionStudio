#!/usr/bin/env python3
"""Build a private, locally importable kit from a user-authorized MP3/WAV."""
import argparse
import subprocess
import tempfile
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import analyze, rhythm
from kitpack import export_kit

RATE = 44100
KEYS = {0: "Z", 1: "X", 2: "C", 3: "V", 4: "A", 5: "S", 6: "D", 7: "F",
        8: "Q", 9: "W", 10: "E", 11: "R", 12: "1", 13: "2", 14: "3", 15: "4"}


def _slice(source, start, duration, label, category, bpm, outdir, transient=False):
    first, count = round(start * RATE), round(duration * RATE)
    audio = source[first:first + count].copy()
    if len(audio) != count or count < 1:
        raise ValueError("A requested excerpt falls outside the decoded recording.")
    if transient:
        fade = min(len(audio) // 2, round(.003 * RATE))
        if fade:
            ramp = np.linspace(0, 1, fade, dtype=np.float32)
            audio[:fade] *= ramp[:, None]
            audio[-fade:] *= ramp[::-1, None]
    name = f"{label.lower().replace(' ', '-')}-{start:.3f}s.wav"
    path = outdir / name
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "f32le", "-ar", str(RATE),
                    "-ac", "2", "-i", "pipe:0", "-c:a", "pcm_f32le", "-y", str(path)],
                   input=audio.astype("<f4", copy=False).tobytes(), check=True)
    return {"name": label, "category": category, "path": str(path),
            "start": 0.0, "duration": duration, "source_bpm": bpm,
            "source_start": start, "source_end": start + duration,
            "loop_start": 0.0, "loop_end": duration, "fit": True}


def _pattern(name, bpm, bars, bank, placements):
    return {"name": name, "bpm": bpm, "bars": bars, "bank": bank,
            "events": [dict(pad=pad, step=step, velocity=velocity, **({"reverse": True} if reverse else {}))
                       for pad, step, velocity, reverse in placements]}


def build(source_file, destination):
    source_file = Path(source_file).resolve()
    analysis = analyze(source_file, force=True)
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(source_file),
                                   "-map", "0:a:0", "-vn", "-ac", "2", "-ar", str(RATE),
                                   "-f", "f32le", "pipe:1"])
    source = np.frombuffer(raw, "<f4").reshape(-1, 2)
    del raw
    mono_12k = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(source_file),
                                        "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "12000",
                                        "-f", "f32le", "pipe:1"])
    mono = np.frombuffer(mono_12k, "<f4")
    envelope = np.abs(mono[:len(mono) // 120 * 120].reshape(-1, 120)).max(axis=1)
    # Candidate windows came from the local tempo scan; they are not asserted to
    # be all advertised variations or a human-verified taxonomy.
    regions = {"A": (8.0, 18.0), "B": (44.0, 54.0), "C": (100.0, 110.0)}
    with tempfile.TemporaryDirectory(prefix="fusion-amen-kit-") as folder:
        outdir = Path(folder)
        banks, patterns, notes = {}, [], []
        for bank, (left, right) in regions.items():
            bpm, phase, confidence = rhythm(envelope[round(left * 100):round(right * 100)])
            if not bpm or confidence < .15:
                raise ValueError(f"Rhythm analysis was too uncertain for bank {bank} ({confidence:.2f}).")
            bpm = round(bpm)
            bar = 240 / bpm
            half = bar / 2
            anchor = left + phase
            if anchor + bar * 5 > analysis["duration"]:
                raise ValueError("Analyzed loop exceeds the recording duration.")
            pads = {}
            peaks = []
            env = envelope[round(anchor * 100):round((anchor + bar * 2) * 100)]
            for i in range(1, len(env) - 1):
                if env[i] >= env[i-1] and env[i] > env[i+1] and env[i] > np.percentile(env, 78):
                    peaks.append(anchor + i / 100)
            clean = []
            for peak in peaks:
                if all(abs(peak - previous) > .22 for previous in clean):
                    clean.append(peak)
            if len(clean) < 4:
                raise ValueError(f"Too few distinct transient candidates in bank {bank}.")
            for pad, onset in enumerate(clean[:4]):
                start = max(anchor, onset - .006)
                pads[str(pad)] = _slice(source, start, .18, f"Transient candidate {pad + 1}",
                                         "unclassified transient; not isolated", bpm, outdir, True)
            for i in range(4):
                start = anchor + i * bpm / 60
                pads[str(4 + i)] = _slice(source, start, bpm / 60, f"One beat chop {i + 1}",
                                           "rhythmic chop", bpm, outdir)
            for i in range(4):
                start = anchor + i * half
                pads[str(8 + i)] = _slice(source, start, half, f"Half bar loop {i + 1}",
                                           "half-bar loop", bpm, outdir)
            for i in range(2):
                start = anchor + i * bar
                pads[str(12 + i)] = _slice(source, start, bar, f"One bar loop {i + 1}",
                                            "one-bar loop", bpm, outdir)
            for i in range(2):
                start = anchor + i * bar * 2
                pads[str(14 + i)] = _slice(source, start, bar * 2, f"Two bar loop {i + 1}",
                                            "two-bar loop", bpm, outdir)
            banks[bank] = {"name": f"Source variation {bank} · {bpm} BPM", "pads": pads}
            notes.append({"bank": bank, "window_start": left, "window_end": right,
                          "bpm": bpm, "phase_offset": phase, "confidence": confidence,
                          "anchor": anchor})
            if bank == "A":
                patterns.append(_pattern("Classic jungle", bpm, 2, bank,
                    [(8, 0, 1, False), (9, 8, .92, False), (10, 16, .95, False), (11, 24, .92, False),
                     (0, 4, .72, False), (1, 12, .82, False), (2, 20, .65, False), (3, 28, .75, False)]))
                patterns.append(_pattern("Syncopated breaks", bpm, 2, bank,
                    [(4, 1, .8, False), (5, 7, .85, False), (6, 11, .7, False), (7, 15, .9, False),
                     (8, 16, 1, False), (11, 24, .85, False)]))
            elif bank == "B":
                patterns.append(_pattern("Drum and bass", bpm, 2, bank,
                    [(14, 0, 1, False), (14, 16, .95, False), (0, 0, .75, False),
                     (1, 8, .85, False), (2, 4, .55, False), (3, 12, .75, False), (3, 20, .8, False)]))
                patterns.append(_pattern("Chopped fill", bpm, 1, bank,
                    [(0, 0, .75, False), (2, 3, .7, False), (1, 7, .9, False),
                     (3, 10, .75, False), (0, 12, .8, False), (1, 14, .9, False)]))
            else:
                patterns.append(_pattern("Breakcore edits", bpm, 2, bank,
                    [(8, 0, 1, True), (4, 3, .7, False), (5, 6, .82, True), (10, 8, .9, False),
                     (6, 13, .72, True), (11, 16, .95, False), (7, 21, .82, True), (9, 24, .9, False)]))
                patterns.append(_pattern("Reverse variation", bpm, 2, bank,
                    [(14, 0, 1, True), (14, 16, 1, True), (0, 4, .75, False), (1, 12, .88, True)]))
        metadata = {
            "name": "31 Types of The Amen Break — private analysis kit",
            "creator": "Ean (user-provided source permission)",
            "description": "Three analysis-selected source windows at locally estimated tempos; no isolated kick/snare claims.",
            "source_attribution": f"Keglton, {source_file.name}; source tags and user-provided copy.",
            "license": "Private user-authorized use only. Redistribution rights not established.",
        }
        output = export_kit(destination, metadata, banks, patterns)
        return {"path": str(output), "analysis": analysis, "regions": notes,
                "patterns": [p["name"] for p in patterns], "pad_keys": KEYS,
                "source_duration": analysis["duration"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="authorized local audio recording")
    parser.add_argument("destination", type=Path, help="output .fskit ZIP")
    args = parser.parse_args()
    result = build(args.source, args.destination)
    print(f"Wrote {result['path']}")
    print(f"Full-file estimate: {result['analysis']['bpm']} BPM, confidence {result['analysis']['confidence']}, key {result['analysis']['key']}")
    for region in result["regions"]:
        print(f"Bank {region['bank']}: {region['anchor']:.3f}s, {region['bpm']} BPM, local confidence {region['confidence']:.2f}")
    print("Human listening remains required for musical labels and loop quality.")


if __name__ == "__main__":
    main()
