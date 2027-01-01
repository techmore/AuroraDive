"""Recognize one local WAV. Only the final transcript goes to stdout."""
import argparse
import os
from pathlib import Path
import signal
import subprocess as sp
import sys
import tempfile
import time

CACHE = Path(os.getenv("XDG_CACHE_HOME", Path.home() / ".cache")) / "opensky"
_cancelled = False


class Cancelled(Exception):
    pass


def cancel(*_):
    global _cancelled
    _cancelled = True


def checkpoint():
    if _cancelled:
        raise Cancelled


def stop_group(proc):
    # The ANE CLI may itself spawn a resident encoder worker.
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=.35)
        except sp.TimeoutExpired:
            pass
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait(timeout=.5)


def run(args, timeout, capture=False):
    checkpoint()
    with sp.Popen(args, stdin=sp.DEVNULL, stdout=sp.PIPE if capture else sp.DEVNULL,
                  stderr=sp.DEVNULL, start_new_session=True) as proc:
        end = time.monotonic() + timeout
        try:
            while True:
                checkpoint()
                remaining = end - time.monotonic()
                if remaining <= 0:
                    raise sp.TimeoutExpired(args, timeout)
                try:
                    output, _ = proc.communicate(timeout=min(.1, remaining))
                    break
                except sp.TimeoutExpired:
                    continue
            checkpoint()
            if proc.returncode in (-signal.SIGTERM, -signal.SIGINT, 130, 143):
                raise Cancelled
            if proc.returncode:
                raise sp.CalledProcessError(proc.returncode, args)
            return (output or b"").decode("utf-8").strip()
        except (Cancelled, sp.TimeoutExpired):
            stop_group(proc)
            raise


def recognize(wav):
    wav = Path(wav).resolve()
    if not wav.is_file():
        raise FileNotFoundError
    if os.getenv("AURORADIVE_STT") == "ane":
        try:
            with tempfile.TemporaryDirectory(prefix="auroradive-stt-") as tmp:
                result = Path(tmp) / "result"
                run(["mlx-omarchy-parakeet", "transcribe", str(wav), "--out", str(result)],
                    timeout=30)
                checkpoint()
                text = (result / "transcript.txt").read_text(encoding="utf-8").strip()
                if text:
                    return text
                raise ValueError
        except (OSError, sp.SubprocessError, ValueError):
            checkpoint()
            print("Parakeet unavailable or failed. Using local Whisper.", file=sys.stderr)
    checkpoint()
    return run(["whisper-cli", "-m", str(CACHE / "ggml-base.en.bin"), "-nt", "-np",
                "-l", "en", "-t", "4", "-f", str(wav)], timeout=60, capture=True)


def main():
    signal.signal(signal.SIGINT, cancel)
    signal.signal(signal.SIGTERM, cancel)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", type=Path)
    args = parser.parse_args()
    try:
        text = recognize(args.wav)
        checkpoint()
        if not text:
            return 1
        print(text)
        return 0
    except Cancelled:
        return 130
    except (OSError, sp.SubprocessError, ValueError):
        print("Local transcription failed.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
