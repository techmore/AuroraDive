"""One local mlx-omarchy dictation worker, with at most one queued final."""
from array import array
import json
import struct
import sys
from PyQt6.QtCore import QProcess, QTimer


def frame(seq, pcm):
    samples = array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    floats = array("f", (s / 32768 for s in samples))
    if sys.byteorder != "little":
        floats.byteswap()
    payload = floats.tobytes()
    header = json.dumps(dict(op="transcribe", id=seq, sample_rate=16000,
                             deadline_ms=15000, payload_bytes=len(payload))).encode()
    return struct.pack("<Q", len(header)) + header + payload


class AneLive:
    def __init__(self, path, parent):
        self.process = QProcess(parent)
        self.process.setStandardErrorFile(QProcess.nullDevice())
        self.process.readyReadStandardOutput.connect(self.read)
        self.process.errorOccurred.connect(self.failed)
        self.process.finished.connect(self.failed)
        self.timer = QTimer(parent)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.failed)
        self.enabled = True
        self.pending = self.callback = None
        self.buf = bytearray()
        self.seq = 0
        self.process.start(path, [])
        self.submit(bytes(32000), lambda _: None)

    def cancel(self):
        # Drain an in-flight reply without ever delivering it to a later turn.
        self.pending = None
        if self.callback:
            self.callback = lambda _: None

    def submit(self, pcm, callback, final=False):
        if not self.enabled:
            callback(None)
            return
        if self.callback:
            if final:
                self.pending = (bytes(pcm), callback)
            return
        self.seq += 1
        self.callback = callback
        self.timer.start(30000 if self.seq == 1 or final else 6000)
        data = frame(self.seq, pcm)
        if self.process.write(data) != len(data):
            self.failed()

    def read(self):
        self.buf.extend(bytes(self.process.readAllStandardOutput()))
        if not self.enabled or len(self.buf) < 8:
            return
        size, = struct.unpack_from("<Q", self.buf)
        if size > 262144:
            return self.failed()
        if len(self.buf) < 8 + size:
            return
        try:
            result = json.loads(self.buf[8:])
            if (result["id"] != self.seq or not result["ok"] or result.get("payload_bytes")
                    or not isinstance(result["transcript"], str)):
                return self.failed()
            raw = result["transcript"].encode()
        except (KeyError, ValueError, TypeError):
            return self.failed()
        self.timer.stop()
        self.buf.clear()
        done, self.callback = self.callback, None
        if done:
            done(raw)
        if self.pending:
            args, self.pending = self.pending, None
            self.submit(*args, final=True)

    def failed(self, *_):
        if not self.enabled:
            return
        self.enabled = False
        self.timer.stop()
        done = self.pending[1] if self.pending else self.callback
        self.pending = self.callback = None
        self.process.kill()
        print("ANE worker unavailable, falling back to local CPU", flush=True)
        if done:
            done(None)

    def close(self):
        self.cancel()
        self.enabled = False
        self.timer.stop()
        self.process.closeWriteChannel()
        if not self.process.waitForFinished(1000):
            self.process.kill()
            self.process.waitForFinished(500)
