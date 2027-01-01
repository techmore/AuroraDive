"""No model, hardware, microphone or real subprocess is used."""
import contextlib
import io
import os
from pathlib import Path
import signal
import subprocess as sp
import tempfile
import unittest
from unittest.mock import patch

import recognize as stt


class RecognitionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.wav = Path(tmp.name) / "private.wav"
        self.wav.touch()
        self.enterContext(patch.dict(os.environ, {"AURORADIVE_STT": "ane"}))
        self.enterContext(patch.object(stt, "_cancelled", False))
        self.enterContext(patch.object(stt.sys, "argv", ["recognize.py", str(self.wav)]))
        self.enterContext(patch("recognize.signal.signal"))
        self.out = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.err = self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    @patch("recognize.run")
    def test_default(self, run):
        del os.environ["AURORADIVE_STT"]
        run.return_value = "local"
        self.assertEqual(stt.main(), 0)
        self.assertEqual(run.call_args.args[0][0], "whisper-cli")
        self.assertEqual(self.out.getvalue(), "local\n")

    @patch("recognize.run")
    def test_ane(self, run):
        def worker(argv, timeout):
            self.assertEqual(argv[:4], ["mlx-omarchy-parakeet", "transcribe", str(self.wav), "--out"])
            folder = Path(argv[4])
            folder.mkdir()
            (folder / "transcript.txt").write_text("one result\n")
        run.side_effect = worker
        self.assertEqual(stt.main(), 0)
        run.assert_called_once()
        self.assertEqual(self.out.getvalue(), "one result\n")
        self.assertFalse(Path(run.call_args.args[0][-1]).exists())

    @patch("recognize.run")
    def test_fallback(self, run):
        for error in (FileNotFoundError("private.wav"), sp.TimeoutExpired("ane", 30),
                      sp.CalledProcessError(1, "ane"), ""):
            with self.subTest(error=error):
                run.reset_mock()
                run.side_effect = [error, "fallback"]
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(stt.main(), 0)
                self.assertEqual(output.getvalue(), "fallback\n")
                self.assertEqual(run.call_count, 2)
                self.assertEqual(run.call_args.args[0][-1], str(self.wav))
                self.assertNotIn("private", self.err.getvalue())

    @patch("recognize.os.killpg")
    @patch("recognize.sp.Popen")
    def test_interrupt(self, popen, killpg):
        proc = popen.return_value.__enter__.return_value
        proc.pid = 123
        def interrupt(timeout):
            stt.cancel()
            raise sp.TimeoutExpired("ane", timeout)
        proc.communicate.side_effect = interrupt
        self.assertEqual(stt.main(), 130)
        popen.assert_called_once()
        killpg.assert_any_call(123, signal.SIGTERM)
        self.assertEqual(self.out.getvalue(), "")
        self.assertEqual(self.err.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
