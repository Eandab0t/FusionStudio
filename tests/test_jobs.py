import tempfile, threading, unittest, time
from pathlib import Path
from jobs import run, export


class Jobs(unittest.TestCase):
    def test_cancel(self):
        cancel = threading.Event()
        threading.Timer(0.15, cancel.set).start()
        start = time.monotonic()
        with self.assertRaisesRegex(ValueError, "Cancelled"):
            run(["sleep", "15"], cancel, print)
        self.assertLess(time.monotonic() - start, 2)

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "protected.wav"
            path.write_bytes(b"original")
            with self.assertRaises(ValueError):
                export(path, [], [], 2, threading.Event(), print)
            self.assertEqual(path.read_bytes(), b"original")
