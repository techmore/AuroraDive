"""Turn-based local speech for KDE. No live input until explicitly requested."""
import argparse
import http.client
import json
import os
from pathlib import Path
import signal
import subprocess as sp
import sys
import tempfile
import time
import wave

import apps
import guide
import point

CACHE = Path(os.getenv("XDG_CACHE_HOME", Path.home() / ".cache")) / "opensky"
HELP = "Ask what apps are open, say write followed by a note, circle followed by a label, or say stop."


def record(path):
    with sp.Popen(["pw-record", "--rate=16000", "--channels=1", "--format=s16", path]) as proc:
        try:
            time.sleep(0.15)
            if proc.poll() is not None:
                raise RuntimeError("PipeWire recording failed")
            print("Listening for four seconds…", flush=True)
            try:
                proc.wait(timeout=4)
                raise RuntimeError("Recording ended early")
            except sp.TimeoutExpired:
                pass
        finally:
            proc.send_signal(signal.SIGINT)
            try:
                proc.wait(timeout=2)
            except sp.TimeoutExpired:
                proc.kill()


def transcribe(path):
    model = CACHE / "ggml-base.en.bin"
    if not model.is_file():
        raise RuntimeError("Run linux/setup first to download Whisper")
    return guide.run("whisper-cli", "-m", model, "-l", "en", "-nt", "-np",
                     "-t", "4", "-f", path).strip()


def answer(text, image=None, output=None):
    text = text.strip().rstrip(".?!").strip()
    intent = text.casefold()
    if intent in {"quit", "exit", "stop", "goodbye"}:
        return "Goodbye.", True
    if intent in {"what apps are open", "list apps", "what's open", "what applications are open",
                  "which apps are open", "what apps are running", "what is open"}:
        try:
            names = apps.visible()
        except (OSError, RuntimeError, ValueError, KeyError, IndexError, TypeError):
            return "I couldn't reach Cua Driver.", False
        return ("I see " + ", ".join(n[:45] for n in names[:8]) + "."
                if names else "I couldn't see any apps."), False
    if intent.startswith("write ") and text[6:].strip():
        try:
            guide.run(Path(__file__).with_name("overlay"), text[6:].strip()[:240])
        except (sp.CalledProcessError, OSError):
            return "The overlay was unavailable.", False
        return "Done.", False
    if intent.startswith("circle ") and text[7:].strip():
        label = text[7:].strip()
        try:
            if image or output:
                guide.preview(label, image, output)
            else:
                point.point(label)
        except SystemExit as exc:
            return str(exc), False
        except (sp.CalledProcessError, OSError):
            return "I couldn't create the preview.", False
        return f"I marked {label}.", False
    return HELP, False


def synthesize(text, path, engine, stream=False):
    if engine == "qwen":
        conn = http.client.HTTPConnection("127.0.0.1", 18765, timeout=60)
        try:
            body = json.dumps(dict(input=text, voice="ryan", language="English",
                                   response_format="pcm" if stream else "wav", seed=42))
            conn.request("POST", "/v1/audio/speech", body, {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError(f"Qwen returned HTTP {response.status}")
            if stream:
                with sp.Popen(["pw-play", "--raw", "--format=s16", "--channels=1",
                               "--rate=24000", "-"], stdin=sp.PIPE) as player:
                    while chunk := response.read(4096):
                        player.stdin.write(chunk)
                    player.stdin.close()
                    if player.wait():
                        raise RuntimeError("Playback failed")
                return
            path.write_bytes(response.read(8000000))
        finally:
            conn.close()
    else:
        sp.run(["espeak-ng", "-v", "en-us", "-s", "160", "-w", path, "--stdin"],
               input=text, text=True, check=True)
    with wave.open(str(path)) as wav:
        if not wav.getnframes():
            raise RuntimeError("Empty speech response")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--wav", type=Path, help="one prerecorded command")
    source.add_argument("--text", help="one typed command")
    parser.add_argument("--tts", choices=["espeak", "qwen"], default="espeak")
    parser.add_argument("--reply", type=Path, help="save speech instead of playing")
    parser.add_argument("--image", type=Path, help="use an existing PNG for Circle")
    parser.add_argument("--output", type=Path, help="save the marked PNG")
    args = parser.parse_args()
    once = args.wav is not None or args.text is not None
    if not once and (args.reply or args.output):
        parser.error("Use --text or --wav when saving files")
    while True:
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "input.wav"
            reply = Path(folder) / "reply.wav"
            if not once:
                if input("Enter to speak · q to quit > ").strip().lower() == "q":
                    return
                record(audio)
            text = args.text if args.text is not None else transcribe(args.wav or audio)
            print("Heard:", text, flush=True)
            message, done = answer(text, args.image, args.output)
            print(message, flush=True)
            stream = args.tts == "qwen" and not args.reply
            synthesize(message, reply, args.tts, stream)
            if args.reply:
                with args.reply.open("xb") as out:
                    out.write(reply.read_bytes())
            elif not stream:
                sp.run(["pw-play", reply], check=True)
            if once or done:
                return


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        pass
    except (OSError, sp.CalledProcessError, RuntimeError, wave.Error, http.client.HTTPException) as exc:
        sys.exit(f"Voice failed: {exc}")
