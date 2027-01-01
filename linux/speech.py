"""Local speech API. Drafts are replaceable. Live dictation pastes only words that StableWords confirms."""
from dataclasses import dataclass
from pathlib import Path
import os
import sys
import wave

from cleanup import polish

CACHE = Path(os.getenv("XDG_CACHE_HOME", Path.home() / ".cache")) / "opensky"


def save_audio(path, pcm):
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", ""))
        out.writeframes(pcm)


def whisper_args(path, size, draft=False):
    # Whisper audio context uses 50 positions per second. Leave two seconds of padding.
    context = max(300, (size + 639) // 640 + 100)
    args = ["-m", str(CACHE / "ggml-base.en.bin"), "-nt", "-np", "-l", "en",
            "-t", "4", "-f", str(path)]
    if context < 1500:
        args += ["-ac", str(context)]
    if draft:
        args += ["-bs", "1", "-bo", "1", "-nf"]
    return args


@dataclass(frozen=True)
class Transcript:
    text: str
    final: bool


PARAKEET = Path(__file__).with_name("parakeet") / "transcribe"


class Recognizer:
    """Prepare a local process for signed 16-bit mono PCM at 16 kHz."""

    @property
    def parakeet(self):
        return os.getenv("AURORADIVE_STT") == "parakeet"

    def prepare(self, path, pcm, *, final):
        save_audio(path, pcm)
        if self.parakeet:
            return "bash", ["-c", 'if "$1" "$2"; then exit 0; fi; shift 2; exec whisper-cli "$@"',
                            "parakeet-or-whisper", str(PARAKEET), str(path),
                            *whisper_args(path, len(pcm), draft=not final)]
        if final and os.getenv("AURORADIVE_STT") == "ane":
            return sys.executable, ["-B", str(Path(__file__).with_name("recognize.py")), str(path)]
        return "whisper-cli", whisper_args(path, len(pcm), draft=not final)

    def result(self, raw, *, final):
        text = raw.decode(errors="replace").strip()
        if text in {"[BLANK_AUDIO]", "[ Silence ]", "(silence)"}:
            text = ""
        if not final:
            text = " ".join(text.split())
            if text.startswith(("[", "(")):
                text = ""
        return Transcript(polish(text) if final else text, final)
