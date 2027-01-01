"""Speech adapter contracts with generated PCM. No model or device access."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

from speech import Recognizer, Transcript, whisper_args


class SpeechTests(unittest.TestCase):
    def setUp(self):
        self.engine = Recognizer()
        self.enterContext(patch.dict(os.environ, {"AURORADIVE_STT": "cpu"}))
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "sample.wav"

    def test_preview_preserves_words_and_final_formats(self):
        raw = b"  hello ,world!   how are you?  "
        self.assertEqual(self.engine.result(raw, final=False),
                         Transcript("hello ,world! how are you?", False))
        self.assertEqual(self.engine.result(raw, final=True),
                         Transcript("Hello, world! How are you?", True))

    def test_silence_stays_empty(self):
        for marker in (b"", b"[BLANK_AUDIO]", b"[ Silence ]", b"(silence)"):
            for final in (True, False):
                self.assertEqual(self.engine.result(marker, final=final), Transcript("", final))

    def test_preview_suppresses_noise_and_collapses_line_breaks(self):
        for marker in (b"[music]", b"(noise)"):
            self.assertEqual(self.engine.result(marker, final=False), Transcript("", False))
        self.assertEqual(self.engine.result(b"one\n two\tthree", final=False),
                         Transcript("one two three", False))

    def test_preview_and_final_arguments(self):
        pcm = b"\x01\x00" * 16000
        for final in (True, False):
            executable, args = self.engine.prepare(self.path, pcm, final=final)
            self.assertEqual(executable, "whisper-cli")
            self.assertEqual(args[args.index("-f") + 1], str(self.path))
            for flag in ("-bs", "-bo", "-nf"):
                self.assertEqual(flag in args, not final)
            with wave.open(str(self.path), "rb") as wav:
                self.assertEqual(wav.getparams()[:4], (1, 2, 16000, 16000))
                self.assertEqual(wav.readframes(16000), pcm)

    def test_parakeet_uses_same_model_for_drafts_and_final(self):
        os.environ["AURORADIVE_STT"] = "parakeet"
        for final in (False, True):
            command, args = self.engine.prepare(self.path, bytes(320), final=final)
            self.assertEqual(command, "bash")
            self.assertTrue(args[3].endswith("/parakeet/transcribe"))
            self.assertEqual(args[4], str(self.path))
            self.assertIn("whisper-cli", args[1])
            self.assertEqual("-nf" in args, not final)

    def test_only_final_uses_requested_ane_adapter(self):
        os.environ["AURORADIVE_STT"] = "ane"
        self.assertEqual(self.engine.prepare(self.path, bytes(320), final=False)[0],
                         "whisper-cli")
        executable, args = self.engine.prepare(self.path, bytes(320), final=True)
        self.assertEqual(executable, sys.executable)
        self.assertEqual(Path(args[-2]).name, "recognize.py")
        self.assertEqual(args[-1], str(self.path))

    def test_whisper_context_limits(self):
        for size, context in ((0, 300), (200 * 640, 300), (200 * 640 + 1, 301),
                              (1399 * 640, 1499)):
            args = whisper_args(self.path, size)
            self.assertEqual(args[args.index("-ac") + 1], str(context))
        self.assertNotIn("-ac", whisper_args(self.path, 1400 * 640))


if __name__ == "__main__":
    unittest.main()
