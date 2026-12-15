"""Build the original Night Bus Signal benchmark (run from a Fusion Studio checkout)."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import numpy as np

import beatlab
from engine import FF, analyze, atomic, clip, end, graph, transition
from jobs import export

RATE = 44100
BPM = 128
STEP = 60 / BPM
CHORDS = ([57, 60, 64, 71], [53, 57, 60, 64],
          [60, 64, 67, 74], [55, 59, 62, 69])


def stereo(signal, pan=0):
    return np.column_stack((signal * (1-pan), signal * (1+pan)))


def instrument(bpm, bars, section):
    beat = 60 / bpm
    total = round(RATE * beat * bars * 4)
    mix = np.zeros((total, 2), dtype=np.float32)
    rng = np.random.default_rng(610 + section)

    def put(pos, signal, pan=0):
        start = round(pos * beat * RATE)
        length = min(len(signal), total-start)
        if length > 0:
            mix[start:start+length] += stereo(signal[:length], pan)

    def axis(seconds):
        return np.arange(round(RATE*seconds)) / RATE

    for bar in range(bars):
        chord = CHORDS[bar//2 % 4]
        for i in range(4):
            t = axis(.25)
            kick = .48*np.sin(2*np.pi*(48*t+1.55*(1-np.exp(-46*t))))*np.exp(-16*t)
            put(bar*4+i, kick)
            if i in (1, 3):
                t = axis(.19)
                snare = (.15*rng.normal(0, .6, len(t))+.10*np.sin(2*np.pi*173*t))*np.exp(-23*t)
                put(bar*4+i+.008, snare, .06)
            t = axis(.07)
            hat = np.diff(rng.uniform(-1,1,len(t)), prepend=0)*np.exp(-70*t)*.047
            put(bar*4+i+.5, hat, .34 if i%2 else -.30)
        for i in range(8):
            t = axis(beat*(.37 if i%2 else .45))
            fade = np.minimum(1, t/.012) * np.minimum(1, (t[-1]-t)/.024)
            root = chord[0]-24+(12 if section==2 and i in (3,7) else 0)
            phase = 2*np.pi*440*2**((root-69)/12)*t
            bass = (.155*np.sin(phase)+.047*np.sin(2*phase))*fade
            put(bar*4+i/2+.12, bass)
        t = axis(4*beat)
        for i, note in enumerate(chord):
            phase = 2*np.pi*440*2**((note-69)/12)*t
            fade = np.minimum(1,t/.18)*np.minimum(1,(t[-1]-t)/.23)
            duck = .55+.45*np.minimum(1,(t%beat)/.13)
            synth = (np.sin(phase)+.21*np.sin(2.003*phase)) * fade * duck * (.042 if section==1 else .047)
            put(bar*4,synth,(i-1.5)*.22)
        notes = (0, 2, 1, 3, 2, 1, 0, 3) if section!=1 else (1, 3, 0, 2)
        for i, n in enumerate(notes):
            if section == 0 and i in (1,4,6):
                continue
            t = axis(.23)
            note = chord[n]+(12 if section!=1 else 0)
            phase = 2*np.pi*440*2**((note-69)/12)*t
            pluck = .072*(np.sin(phase)+.39*np.sin(2*phase)*np.exp(-9*t))*np.exp(-12*t)*np.minimum(1,t/.008)
            pos = bar*4+i*4/len(notes)+.25
            put(pos, pluck, (-1)**i*.24)
            put(pos+.75, pluck*.22, -(-1)**i*.26)
    return mix


def write_flac(path, signal):
    pcm = np.clip(signal,-.99,.99).astype("<f4")
    subprocess.run(FF + ["-y","-f","f32le","-ar",str(RATE),"-ac","2","-i","pipe:0",
                         "-c:a","flac","-sample_fmt","s16",str(path)], input=pcm.tobytes(), check=True)


def voice(path, line):
    subprocess.run(FF + ["-y","-f","lavfi","-i",f"flite=text='{line}':voice=slt",
                         "-af","highpass=f=130,acompressor=threshold=0.11:ratio=2.5,volume=0.70",
                         "-ar",str(RATE),"-ac","2","-c:a","flac",str(path)],check=True)


def build(directory):
    from fusion import blank
    src = directory / "Sources"
    src.mkdir(parents=True, exist_ok=True)
    stems = []
    for idx, (name, tempo, bars) in enumerate((("Departure",128,20),("Night junction",122,20),
                                               ("Last stop",128,16))):
        path = src / (name+".flac")
        write_flac(path,instrument(tempo,bars,idx))
        media = analyze(path)
        stems.append((media,tempo,bars))
    vocal_paths = []
    for name, words in (("Signal", "Night bus signal. Stay with the rhythm."),
                        ("Last transmission", "Last stop. Keep the signal alive.")):
        path = src / (name+".flac")
        voice(path, words)
        vocal_paths.append(analyze(path))

    pattern = beatlab.new_pattern(BPM)
    pattern.update(name="Night Bus · MPC fill", bars=2)
    pattern["hits"] = {
        f"{lane}:{step}": {"velocity": velocity}
        for lane, steps in enumerate((
            [(0,.76),(6,.55),(12,.62),(16,.72),(22,.57),(28,.64)],
            [(4,.68),(15,.40),(20,.73),(26,.52),(28,.58),(30,.66),(31,.58)],
            [(i, .3+.1*(i%3)) for i in range(2,32,4)]))
        for step, velocity in steps
    }
    beat_file = src / "MPC fill.wav"
    beatlab.render(pattern, beat_file)
    beat_media = analyze(beat_file)

    project = blank()
    project.update(bpm=BPM, master=2.4, beat_patterns={pattern["id"]: pattern})
    names = ["Departure", "Junction", "Last stop", "Voice", "Vocal chops", "Beat Lab"]
    for lane, name in zip(project["lanes"], names):
        lane["name"] = name
    tracks = []
    for i, (media, tempo, bars) in enumerate(stems):
        c = clip(media, i, 0)
        c.update(bpm=tempo, offset=0, key="Am", length=bars*4*60/tempo, declick=.005)
        tracks.append(c)
    project["back"] = tracks[0]["id"]
    first = transition(tracks[0],tracks[1],16)
    second = transition(tracks[1],tracks[2],16)
    tracks[0].update(tone_points=[[0, .82],[.15,0],[.85,0],[1,.55]])
    tracks[1].update(tone_points=[[0,.68],[.23,0],[.77,0],[1,.3]])
    tracks[2].update(tone_points=[[0,.45],[.28,0],[.81,0],[1,.78]],
                     gain_points=[[0,1],[.87,1],[.98,.24],[1,0]])
    for bar, i in ((4,0),(12,0),(21,1),(28,0),(38,1),(43,0)):
        item = clip(vocal_paths[i],3,(bar*4+.5)*STEP)
        item.update(gain=-7, declick=.009, fx=["Clarity"])
        tracks.append(item)
    for bar in (15,31,45):
        for offset, begin, seconds in ((1,0,.23),(1.5,0,.19),(2.5,.32,.26),(3.25,.32,.22)):
            item = clip(vocal_paths[0],4,(bar*4+offset)*STEP)
            item.update(src=begin,length=seconds,gain=-10,declick=.013,fx=["Radio"])
            tracks.append(item)
    for bar in (14,30,40,44):
        item = clip(beat_media,5,bar*4*STEP)
        item.update(length=8*STEP,bpm=BPM,gain=-13,declick=.005,beat_pattern=pattern["id"],
                    gain_points=[[0,.55],[.65,.88],[1,.38]])
        tracks.append(item)
    project["clips"] = tracks
    project["files"] = list(dict.fromkeys(c["path"] for c in tracks))
    absolute = directory / ".benchmark-local.fusion"
    atomic(absolute,project)
    portable = {**project, "portable_media": True, "files": [str(Path(p).relative_to(directory)) for p in project["files"]],
                "clips": [{**c,"path":str(Path(c["path"]).relative_to(directory))} for c in tracks]}
    atomic(directory / "Night Bus Signal.fusion", portable)
    measurements = dict(sections=[[c["start"],end(c)] for c in tracks[:3]],
                        overlaps=[first,second], stretch=tracks[1]["speed"],
                        analysis=[{k:m[k] for k in ("title","bpm","confidence","key","offset")} for m,_,_ in stems])
    return absolute, measurements


def main():
    from fusion import app, Studio
    from PyQt5.QtTest import QTest
    directory = Path(sys.argv[1]).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    absolute, result = build(directory)
    application = app()
    window = Studio()
    window.load(absolute)
    deadline = time.monotonic()+45
    while window.busy and time.monotonic() < deadline:
        QTest.qWait(25)
    assert not window.busy and len(window.media) == len(window.d["files"])
    cs = window.audible()
    length = max(map(end,cs))
    args = graph(cs,window.d["master"],0,length,offline=True)
    for kind, options in (("wav",["-c:a","pcm_s24le"]),("mp3",["-c:a","libmp3lame","-b:a","320k"])):
        export(directory / ("Night Bus Signal."+kind), args, options, length, threading.Event(), lambda _:None)
    second = directory / ".repeat.wav"
    export(second,args,["-c:a","pcm_s24le"],length,threading.Event(),lambda _:None)
    with second.open("rb") as fd, (directory / "Night Bus Signal.wav").open("rb") as fd2:
        result["repeat_identical"] = hashlib.file_digest(fd,"sha256").digest()==hashlib.file_digest(fd2,"sha256").digest()
    assert result["repeat_identical"]
    second.unlink()
    window.load(directory / "Night Bus Signal.fusion")
    deadline = time.monotonic()+45
    while window.busy and time.monotonic() < deadline:
        QTest.qWait(25)
    result["reload_identical_graph"] = graph(window.audible(), window.d["master"], 0, length, offline=True)==args
    assert result["reload_identical_graph"]
    absolute.unlink()
    result["duration_s"] = length
    atomic(directory / "measurements.json",result)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
