"""Single FFmpeg producer, SDL2 queued stereo PCM. Qt polls only during playback."""

import ctypes as ct
import os, subprocess, tempfile, threading
import numpy as np
from engine import graph, end

RATE = 44100
BPS = RATE * 4
CAPACITY = BPS // 4
LOOP_LIMIT = 30 * BPS


class Spec(ct.Structure):
    _fields_ = [
        ("freq", ct.c_int),
        ("format", ct.c_uint16),
        ("channels", ct.c_uint8),
        ("silence", ct.c_uint8),
        ("samples", ct.c_uint16),
        ("padding", ct.c_uint16),
        ("size", ct.c_uint32),
        ("callback", ct.c_void_p),
        ("userdata", ct.c_void_p),
    ]


class Output:
    def __init__(self):
        self.monitor = None
        s = self.s = ct.CDLL("libSDL2-2.0.so.0")
        s.SDL_GetError.restype = ct.c_char_p
        s.SDL_QueueAudio.argtypes = [ct.c_uint32, ct.c_char_p, ct.c_uint32]
        if s.SDL_InitSubSystem(0x10):
            raise RuntimeError(s.SDL_GetError().decode())
        self.id = s.SDL_OpenAudioDevice(
            None, 0, ct.byref(Spec(RATE, 0x8010, 2, 0, 1024)), None, 0
        )
        if not self.id:
            raise RuntimeError(s.SDL_GetError().decode())

    def queued(self):
        return self.s.SDL_GetQueuedAudioSize(self.id)

    def pause(self, on):
        self.s.SDL_PauseAudioDevice(self.id, int(on))

    def clear(self):
        self.pause(True)
        self.s.SDL_ClearQueuedAudio(self.id)

    def write(self, data):
        if self.s.SDL_QueueAudio(self.id, data, len(data)):
            raise RuntimeError(self.s.SDL_GetError().decode())
        if self.monitor is not None:
            self.monitor(data)

    def close(self):
        self.s.SDL_CloseAudioDevice(self.id)


def reap(p):
    try:
        p.wait(timeout=0.3)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()


def windows(cs, start, stop):
    # Only cut at boundaries without active effects or overlapping clips.
    pending = sorted(
        (c for c in cs if end(c) > start and (stop is None or c["start"] < stop)),
        key=lambda c: c["start"],
    )
    group = []
    edge = start
    for c in pending:
        if len(group) >= 8 and c["start"] >= edge:
            yield group, start, edge
            start = edge
            group = []
        group.append(c)
        edge = max(edge, end(c))
    if not group:
        raise ValueError("No audio at this position.")
    yield group, start, stop


class Playback:
    def __init__(
        self, output, clips, master, start, stop=None, loop=False,
        preview_quality="Balanced",
    ):
        self.out = output
        self.start = start
        self.master = master
        self.preview_quality = preview_quality
        self.parts = windows(clips, start, stop)
        self.sent = 0
        self.underruns = 0
        self.running = False
        self.loop = bytearray() if loop and stop and 0 < stop - start <= 30 else None
        self.repeating = False
        self.offset = 0
        self.peak = 0
        self.source = None
        self.eof = False
        self.open_next()

    def open_next(self):
        self.partial = b""
        part = next(self.parts, None)
        if not part:
            self.repeating = bool(self.loop)
            self.eof = not self.repeating
            return
        clips, start, stop = part
        cmd = graph(
            clips, self.master, start, stop,
            preview_quality=self.preview_quality,
        ) + ["-f", "s16le", "-"]
        self.log = tempfile.TemporaryFile()
        self.source = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=self.log, bufsize=0
        )
        os.set_blocking(self.source.stdout.fileno(), False)

    def replace(self, clips, master):
        # Keep queued samples playing. Start the new graph at the first unsent frame.
        cursor = self.start + self.sent / BPS
        self.release()
        if not any(end(c) > cursor for c in clips):
            self.eof = True
            return
        self.parts = windows(clips, cursor, None)
        self.master = master
        self.eof = False
        self.open_next()

    def close(self):
        self.out.clear()
        self.release()

    def release(self):
        if self.source:
            p = self.source
            self.source = None
            p.stdout.close()
            self.log.close()
            if p.poll() is None:
                p.terminate()
                threading.Thread(target=reap, args=(p,), daemon=True).start()

    def position(self):
        n = self.sent - self.out.queued()
        if self.repeating:
            n %= len(self.loop)
        return self.start + n / BPS

    def pump(self):
        queued = self.out.queued()
        if self.running and not queued and not self.eof:
            self.underruns += 1
            self.running = False
            self.out.pause(True)
        self.peak *= 0.90
        for _ in range(16):
            room = CAPACITY - queued
            if room < 4 or self.eof:
                break
            if self.repeating:
                data = bytes(self.loop[self.offset : self.offset + room])
                self.offset = (self.offset + len(data)) % len(self.loop)
            else:
                p = self.source
                data = p.stdout.read(room - len(self.partial))
                if data is None:
                    break
                if not data:
                    if p.poll() is None:
                        break
                    if p.returncode:
                        self.log.seek(0)
                        raise ValueError(
                            self.log.read(500).decode(errors="replace")
                            or "Audio decoding failed"
                        )
                    if self.partial:
                        raise ValueError("Incomplete final stereo sample")
                    p.stdout.close()
                    self.log.close()
                    self.source = None
                    self.open_next()
                    continue
                data = self.partial + data
                complete = len(data) // 4 * 4
                self.partial, data = data[complete:], data[:complete]
                if not data:
                    continue
                if self.loop is not None:
                    self.loop.extend(data)
                    if len(self.loop) > LOOP_LIMIT:
                        self.loop = None
            if len(data) % 4:
                raise ValueError("Incomplete stereo sample")
            self.out.write(data)
            self.sent += len(data)
            queued += len(data)
            pcm = np.frombuffer(data, dtype="<i2")
            self.peak = max(self.peak, int(pcm.max()) / 32768, -int(pcm.min()) / 32768)
        if not self.running and (queued >= BPS // 12 or self.eof and queued):
            self.out.pause(False)
            self.running = True
        return not self.eof or queued > 0
