import tempfile, threading, unittest, time
from pathlib import Path
from jobs import run, export, reserve_paths


class Jobs(unittest.TestCase):
    def test_same_output_is_reserved_and_released(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "mix.wav"
            with reserve_paths([output]):
                ready = threading.Event()
                result = []
                def contender():
                    ready.set()
                    try:
                        with reserve_paths([output]):
                            result.append("incorrectly acquired")
                    except ValueError as exc:
                        result.append(str(exc))
                thread = threading.Thread(target=contender)
                thread.start()
                ready.wait(1)
                thread.join(1)
                self.assertEqual(len(result), 1)
                self.assertIn("Another background job", result[0])
            with reserve_paths([output]):
                pass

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
