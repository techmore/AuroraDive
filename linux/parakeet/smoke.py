"""Smoke tests and timings for the installed Parakeet backend. Run ./test."""
import os
from pathlib import Path
import re
import signal
import socket
import statistics
import struct
import subprocess as sp
import tempfile
import time
import unittest
import wave

TRANSCRIBE = Path(__file__).with_name("transcribe")
PHRASES = [
    "What apps are open?",
    "Circle the save button.",
    "Please remind me to call the bakery on Friday morning.",
]


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def write(path, pcm, rate=16000):
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, rate, 0, "NONE", ""))
        out.writeframes(pcm)


def speak(phrase):
    speech = sp.check_output(["espeak-ng", "-v", "en-us", "-s", "150", "--stdout", phrase])
    return sp.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000",
                   "-f", "s16le", "pipe:1"], input=speech, capture_output=True, check=True).stdout


class Smoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="adp-")
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = Path(tmp.name)
        cls.speech = [speak(phrase) for phrase in PHRASES]
        cls.wavs = [cls.tmp / f"{i}.wav" for i in range(len(PHRASES))]
        for path, pcm in zip(cls.wavs, cls.speech):
            write(path, pcm)

    def setUp(self):
        runtime = tempfile.TemporaryDirectory(prefix="adr-")
        self.addCleanup(runtime.cleanup)
        self.env = {**os.environ, "XDG_RUNTIME_DIR": runtime.name}
        self.dir = Path(runtime.name) / "auroradive-parakeet"
        self.addCleanup(self.call, "--stop")

    def call(self, *args, **env):
        return sp.run([TRANSCRIBE, *args], env={**self.env, **env}, stdin=sp.DEVNULL,
                      capture_output=True, text=True, timeout=60)

    def text(self, *args, **env):
        result = self.call(*args, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def pids(self):
        found = []
        for entry in Path("/proc").glob("[0-9]*"):
            try:
                environ = (entry / "environ").read_bytes().split(b"\0")
                if (entry / "comm").read_text().strip() == "parakeetd" and \
                        f"XDG_RUNTIME_DIR={self.env['XDG_RUNTIME_DIR']}".encode() in environ:
                    found.append(int(entry.name))
            except OSError:
                pass
        return found

    def connect(self):
        peer = socket.socket(socket.AF_UNIX)
        self.addCleanup(peer.close)
        peer.settimeout(30)
        peer.connect(str(self.dir / "socket"))
        return peer

    def test_transcripts_and_timing(self):
        # Capturing output also proves that the daemon does not hold the caller's pipe.
        start = time.perf_counter()
        self.assertEqual(words(self.text(self.wavs[0])), words(PHRASES[0]))
        print(f"\ncold start and first clip {time.perf_counter() - start:.2f} s")
        daemon = self.pids()
        self.assertEqual(len(daemon), 1)
        for phrase, path, pcm in zip(PHRASES, self.wavs, self.speech):
            times = []
            for _ in range(10):
                start = time.perf_counter()
                text = self.text(path)
                times.append((time.perf_counter() - start) * 1000)
                self.assertEqual(words(text), words(phrase))
            print(f"{len(pcm) / 32000:.2f} s clip: median {statistics.median(times):.0f} ms, "
                  f"max {max(times):.0f} ms  {text.strip()}")
        times = []
        for _ in range(10):
            start = time.perf_counter()
            self.text("--warm")
            times.append((time.perf_counter() - start) * 1000)
        print(f"client and IPC overhead: median {statistics.median(times):.1f} ms")
        self.assertEqual(self.pids(), daemon)

        # mic.py stops at 60 seconds. Accuracy on long audio is reported, not asserted.
        gap = bytes(16000)
        clip = gap.join(self.speech * 12)[:60 * 32000]
        long = self.tmp / "long.wav"
        write(long, clip)
        start = time.perf_counter()
        count = len(words(self.text(long)))
        print(f"{len(clip) / 32000:.0f} s clip: {time.perf_counter() - start:.2f} s, {count} words")
        status = Path(f"/proc/{daemon[0]}/status").read_text()
        for key in ("VmRSS", "VmHWM"):
            print(key, int(re.search(key + r":\s+(\d+)", status)[1]) // 1024, "MiB")

    def test_privacy(self):
        self.text("--warm")
        self.assertEqual(self.dir.stat().st_mode & 0o777, 0o700)
        for path in self.dir.iterdir():
            self.assertEqual(path.stat().st_mode & 0o077, 0, path)
        self.text(self.wavs[0])
        self.assertNotIn("apps", (self.dir / "log").read_text())
        self.text("--stop")
        self.dir.chmod(0o755)
        result = self.call(self.wavs[0])
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("not a private directory", result.stderr)
        self.dir.chmod(0o700)

    def test_no_speech(self):
        path = self.tmp / "silence.wav"
        for size in (0, 2, 3200, 9600, 64000):
            write(path, bytes(size))
            self.assertEqual(self.text(path), "", size)

    def test_bad_input(self):
        bad = self.tmp / "bad.wav"
        bad.write_bytes(b"not audio")
        rate = self.tmp / "rate.wav"
        write(rate, bytes(3200), 44100)
        long = self.tmp / "toolong.wav"
        write(long, bytes(121 * 32000))
        for path in (bad, rate, long, self.tmp / "missing.wav"):
            result = self.call(path)
            self.assertEqual((result.returncode, result.stdout), (1, ""), path)
            self.assertTrue(result.stderr)
        self.assertEqual(self.pids(), [])
        self.assertEqual(self.call().returncode, 2)

    def test_simultaneous_cold_clients_share_one_daemon(self):
        jobs = [sp.Popen([TRANSCRIBE, self.wavs[i % 3]], env=self.env, text=True,
                         stdout=sp.PIPE, stderr=sp.PIPE) for i in range(6)]
        for i, job in enumerate(jobs):
            out, err = job.communicate(timeout=60)
            self.assertEqual(words(out), words(PHRASES[i % 3]), err)
        time.sleep(2.5)  # Daemons that lost the lock give up after two seconds.
        self.assertEqual(len(self.pids()), 1)

    def test_restart_after_kill(self):
        self.text("--warm")
        os.kill(self.pids()[0], signal.SIGKILL)
        self.assertEqual(words(self.text(self.wavs[1])), words(PHRASES[1]))

    def test_idle_exit_and_restart(self):
        self.text("--warm", AURORADIVE_PARAKEET_IDLE="1")
        end = time.monotonic() + 10
        while self.pids() and time.monotonic() < end:
            time.sleep(.05)
        self.assertEqual(self.pids(), [])
        self.assertFalse((self.dir / "socket").exists())
        self.assertEqual(words(self.text(self.wavs[0])), words(PHRASES[0]))

    def test_misbehaving_clients(self):
        self.text("--warm")
        daemon = self.pids()
        for data in (b"", b"T", b"T" + struct.pack("=I", 2**32 - 1),
                     b"T" + struct.pack("=I", 3) + b"abc",
                     b"T" + struct.pack("=I", 32000) + b"short"):
            peer = self.connect()
            self.assertEqual(peer.recv(1), b"R")
            peer.sendall(data)
            peer.close()
        self.assertEqual(words(self.text(self.wavs[0])), words(PHRASES[0]))
        peer = self.connect()  # A stalled client is dropped after five seconds.
        start = time.monotonic()
        self.assertEqual(words(self.text(self.wavs[0])), words(PHRASES[0]))
        self.assertLess(time.monotonic() - start, 8)
        self.assertEqual(self.pids(), daemon)

    def test_killed_drafts_are_skipped(self):
        self.text("--warm")
        long = self.tmp / "draft.wav"
        write(long, bytes(8000).join(self.speech * 12)[:60 * 32000])
        start = time.monotonic()
        self.text(long)
        single = time.monotonic() - start
        drafts = [sp.Popen([TRANSCRIBE, long], env=self.env, stdout=sp.DEVNULL,
                           stderr=sp.DEVNULL) for _ in range(5)]
        time.sleep(.2)
        for draft in drafts:
            draft.kill()
            draft.wait()
        start = time.monotonic()
        self.assertEqual(words(self.text(self.wavs[0])), words(PHRASES[0]))
        # At most the draft already being decoded may delay the final pass.
        self.assertLess(time.monotonic() - start, 2 * single + .5)

    def test_missing_model_fails(self):
        start = time.monotonic()
        result = self.call(self.wavs[0], AURORADIVE_PARAKEET_MODEL="/nonexistent")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertLess(time.monotonic() - start, 15)
        self.assertIn("/nonexistent", (self.dir / "log").read_text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
