import unittest, threading, tempfile, subprocess, functools, shutil
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from unittest.mock import patch
import acquisition as a
from engine import analyze


def opts(folder, **kw):
    return dict(
        dict(
            folder=str(folder),
            format="flac",
            rate=0,
            bitrate=0,
            normalize=False,
            silence=False,
            title="",
            height=0,
            start=0,
            stop=0,
        ),
        **kw
    )


class Broken(SimpleHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Content-Length", "800000")
        self.end_headers()
        self.wfile.write(b"partial")
        self.close_connection = True


class Media(unittest.TestCase):
    @unittest.skipUnless(a.installed(), "requires verified local yt-dlp")
    def test_interrupted(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Broken)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with self.assertRaises(ValueError):
            a.execute(
                "http://127.0.0.1:%s/broken.mp3" % server.server_port,
                True,
                opts(self.root),
                self.ev,
                lambda *args: None,
            )
        self.assertFalse(list(self.root.glob("*.flac")))
        self.assertFalse(list(self.root.glob(".fusion-*")))

    def test_tools(self):
        with patch.object(a, "WHEEL", self.src):
            self.assertFalse(a.installed())
        import jobs

        with self.assertRaisesRegex(ValueError, "Demucs"):
            jobs.separate(self.src, "Vocals", "Fast", self.ev, print)

    def test_silence(self):
        src = self.root / "gaps.wav"
        subprocess.check_call(
            a.FF
            + [
                "-f",
                "lavfi",
                "-i",
                "sine=440:d=2",
                "-af",
                "adelay=1500:all=1",
                str(src),
            ]
        )
        dest = a.execute(
            str(src), False, opts(self.root, silence=True), self.ev, lambda *args: None
        )
        self.assertAlmostEqual(analyze(dest)["duration"], 2, delta=0.1)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ev = threading.Event()
        self.src = self.root / "a ; $(echo fail).mp4"
        subprocess.check_call(
            a.FF
            + [
                "-f",
                "lavfi",
                "-i",
                "color=blue:s=80x60:d=3",
                "-f",
                "lavfi",
                "-i",
                "sine=440:d=3",
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                str(self.src),
            ]
        )

    def runjob(self, **kw):
        return a.execute(
            str(self.src), False, opts(self.root, **kw), self.ev, lambda *args: None
        )

    def test_formats(self):
        for fmt in [*a.AUDIO, *a.VIDEO]:
            path = self.runjob(format=fmt)
            self.assertAlmostEqual(analyze(path)["duration"], 3, delta=0.1)
            if fmt in a.VIDEO:
                self.assertTrue(
                    any(
                        s["codec_type"] == "video"
                        for s in a.probe(path, self.ev)["streams"]
                    )
                )

    def test_cut(self):
        path = self.runjob(
            format="mp3",
            title="../../bad|$name",
            start=0.5,
            stop=1.6,
            normalize=True,
            rate=48000,
            bitrate=128,
        )
        self.assertEqual(path.parent, self.root)
        self.assertAlmostEqual(analyze(path)["duration"], 1.1, delta=0.03)
        self.assertEqual(a.probe(path, self.ev)["streams"][0]["sample_rate"], "48000")
        self.assertNotEqual(self.runjob(), self.runjob())

    def test_guard(self):
        for bad in [
            "file:///etc/passwd",
            "--exec",
            "https://name:pw@test/",
            "ftp://ftp.org",
            "https://example.org/\n",
        ]:
            with self.assertRaises(ValueError):
                a.check_url(bad)
        with patch.object(a, "installed", return_value=False), self.assertRaises(
            ValueError
        ):
            a.ytdlp()
        with patch(
            "shutil.disk_usage",
            return_value=shutil.disk_usage(self.root)._replace(free=10),
        ), self.assertRaises(OSError):
            self.runjob()
        self.ev.set()
        with self.assertRaises(InterruptedError):
            self.runjob()

    @unittest.skipUnless(a.installed(), "requires verified local yt-dlp")
    def test_http(self):
        shutil.copy(self.src, self.root / "sample.mp4")
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(SimpleHTTPRequestHandler, directory=str(self.root)),
        )
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:%s/" % server.server_port
        dest = a.execute(url + "sample.mp4", True, opts(self.root), self.ev, print)
        self.assertAlmostEqual(analyze(dest)["duration"], 3, delta=0.1)
        with self.assertRaises(ValueError):
            a.inspect_url(url + "missing.mp4", self.ev, print)


if __name__ == "__main__":
    unittest.main()
