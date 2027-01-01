"""AuroraDive dictation. A new invocation toggles the existing session."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

from PyQt6.QtCore import QProcess, QTimer, Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QApplication, QDialog, QLabel, QPushButton,
                             QPlainTextEdit, QVBoxLayout, QSystemTrayIcon, QMenu)
from ane_live import AneLive
from speech import CACHE, PARAKEET, Recognizer
from paste import PortalPaste
from focus import FocusGuard
from inline import StableWords
from live import LiveInsert
from feedback import cue


class Mic(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AuroraDive · Dictation")
        self.setMinimumWidth(410)
        self.setWindowIcon(QIcon.fromTheme("audio-input-microphone"))
        self.state = "idle"
        self.portal = PortalPaste()
        self.guard = FocusGuard()
        self.live = LiveInsert(self.portal, self.guard)
        self.words = None  # Set while this recording inserts into the focused window.
        self.background = False
        self.indicator = QProcess(self)
        self.temp = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.stop)
        self.rec = QProcess(self)
        self.engine = Recognizer()
        path = os.getenv("AURORADIVE_ANE_WORKER")
        self.ane = AneLive(path, self) if self.engine.parakeet and path else None
        self.warm = QProcess(self)
        self.pcm = bytearray()
        self.preview = QProcess(self)
        self.preview.finished.connect(self.preview_ready)
        self.rec.readyReadStandardOutput.connect(self.read_audio)
        self.rec.started.connect(lambda: cue("start"))
        self.rec.finished.connect(self.recorded)
        self.rec.errorOccurred.connect(self.process_error)
        self.stt = QProcess(self)
        self.stt.finished.connect(self.transcribed)
        self.stt.errorOccurred.connect(self.process_error)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        self.status = QLabel("Ready for dictation")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setStyleSheet("font-size: 18px; font-weight: 600")
        layout.addWidget(self.status)
        layout.addWidget(QLabel("Mic key   ·   Meta + Shift + D   ·   Local Whisper"))
        self.button = QPushButton(self.windowIcon(), "Start dictation")
        self.button.setMinimumHeight(46)
        self.button.clicked.connect(self.toggle)
        layout.addWidget(self.button)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Recording replaces the clipboard with your transcript.")
        self.text.setMaximumHeight(130)
        layout.addWidget(self.text)
        self.copy = QPushButton("Copy edited text")
        self.copy.clicked.connect(self.copy_text)
        layout.addWidget(self.copy)
        self.paste_button = QPushButton("Enable live dictation")
        self.paste_button.clicked.connect(self.toggle_paste)
        layout.addWidget(self.paste_button)
        hint = QLabel("Optional keyboard permission for this session. Close this window, "
                      "focus a text field, then use the dictation shortcut to start and stop. "
                      "Words appear as you speak. Switching windows stops insertion.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.assist = QPushButton("Run text as a spoken command")
        self.assist.setToolTip("Circle captures the current monitor. Write displays text. List apps reads app names.")
        self.assist.clicked.connect(self.command)
        layout.addWidget(self.assist)
        self.worker = QProcess(self)
        self.worker.finished.connect(self.answered)
        self.worker.errorOccurred.connect(self.process_error)
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip("AuroraDive · Toggle dictation")
        self.tray.activated.connect(self.tray_clicked)
        self.menu = QMenu()
        self.menu.addAction("Show transcript", self.show)
        self.menu.addAction("Quit AuroraDive", self.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.show()

    def toggle_paste(self):
        if self.portal.ready:
            self.portal.close()
            self.paste_status(False, "Live dictation disabled.")
        else:
            self.paste_button.setEnabled(False)
            self.status.setText("Waiting for keyboard permission…")
            self.portal.enable(self.paste_status)

    def paste_status(self, approved, message):
        print("Keyboard portal:", message, flush=True)
        self.paste_button.setEnabled(True)
        self.paste_button.setText("Disable live dictation" if approved else "Enable live dictation")
        self.status.setText(message)

    def feedback(self, message):
        self.status.setText(message)
        self.tray.setToolTip("AuroraDive · " + message[:80])
        if self.background and not self.isVisible():
            if self.state == "recording":
                self.indicate("listening")
            elif message.startswith("Copied"):
                self.indicate("copied")
            elif message.startswith("Paste sent"):
                self.indicate("pasted")
            elif message == "Ready for dictation":
                self.indicate("idle")
            else:
                self.indicate("error")

    def indicate(self, phase):
        print("Dictation state:", phase, flush=True)
        launcher = Path(__file__).resolve().with_name("indicator")
        if not launcher.is_file() or os.getenv("QT_QPA_PLATFORM") == "offscreen":
            return
        if self.indicator.state() == QProcess.ProcessState.NotRunning:
            self.indicator.start(str(launcher), [])
        self.indicator.write((phase + "\n").encode())

    def read_audio(self):
        chunk = bytes(self.rec.readAllStandardOutput())
        if self.state not in ("recording", "stopping"):
            return
        self.pcm.extend(chunk)
        if self.state != "recording" or len(self.pcm) < self.next_preview:
            return
        if self.preview.state() != QProcess.ProcessState.NotRunning:
            return
        interval_ms = 320 if self.engine.parakeet else 600
        self.next_preview = len(self.pcm) + interval_ms * 32
        if len(self.pcm) % 2 or max(map(abs, memoryview(self.pcm[-24000:]).cast("h")), default=0) < 160:
            return
        sample = self.pcm[-256000:]
        if self.ane and self.ane.enabled:
            self.ane.submit(sample, self.draft_result)
            return
        path = self.audio.with_name("draft.wav")
        self.preview.start(*self.engine.prepare(path, sample, final=False))

    def preview_ready(self, code, status):
        raw = bytes(self.preview.readAllStandardOutput())
        self.preview.readAllStandardError()
        if not code:
            self.draft_result(raw)

    def draft_result(self, raw):
        if not raw or self.state != "recording":
            return
        draft = self.engine.result(raw, final=False).text
        if not draft:
            return
        if self.words:
            # The words go to the focused field, so keep them off the indicator.
            self.live.append(self.words.update(draft))
        elif self.background:
            self.indicator.write(b"partial " + draft.encode()[-400:] + b"\n")
        else:
            self.text.setPlainText(draft)

    def hotkey(self):
        self.toggle(background=True)

    def command(self):
        text = self.text.toPlainText().strip()
        if not text or self.state != "idle":
            return
        self.state = "answering"
        self.assist.setEnabled(False)
        self.button.setEnabled(False)
        self.status.setText("Working…")
        self.worker.start(str(Path(__file__).resolve().with_name("voice")), ["--text", text])

    def answered(self, code, status):
        lines = bytes(self.worker.readAllStandardOutput()).decode(errors="replace").splitlines()
        self.finish(lines[-1][:60] if lines and code == 0 else "Command failed.")

    def tray_clicked(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.hotkey()

    def toggle(self, *, background=False):
        if self.state == "recording":
            self.stop()
        elif self.state == "idle":
            self.background = background and not self.isVisible()
            if not background:
                self.show()
            if self.engine.parakeet:
                if self.warm.state() == QProcess.ProcessState.NotRunning:
                    self.warm.start(str(PARAKEET), ["--warm"])
            elif not (CACHE / "ggml-base.en.bin").is_file():
                self.feedback("Run linux/setup to install Whisper.")
                return
            self.temp = tempfile.TemporaryDirectory(dir=os.environ.get("XDG_RUNTIME_DIR"))
            self.audio = Path(self.temp.name) / "input.wav"
            self.pcm.clear()
            self.next_preview = (500 if self.engine.parakeet else 800) * 32
            self.state = "recording"
            self.text.clear()
            if self.background and self.portal.ready:
                self.words = StableWords()
                self.live.start()
            self.feedback("Listening · press again to stop · 60 seconds max")
            self.button.setText("Stop and transcribe")
            self.tray.setIcon(QIcon.fromTheme("media-record"))
            self.rec.start("pw-record", ["--rate=16000", "--channels=1",
                                        "--format=s16", "--raw", "--latency=40ms", "-"])
            self.timer.start(60000)

    def stop(self):
        if self.state != "recording":
            return
        self.timer.stop()
        self.state = "stopping"
        if self.preview.state() != QProcess.ProcessState.NotRunning:
            self.preview.kill()
        cue("stop")
        if self.background:
            self.indicate("working")
        self.button.setEnabled(False)
        self.status.setText("Transcribing locally…")
        if self.rec.processId() > 0:
            try:
                os.kill(self.rec.processId(), signal.SIGINT)
            except ProcessLookupError:
                pass
        QTimer.singleShot(2500, self.stop_timeout)

    def stop_timeout(self):
        if self.state == "stopping":
            self.rec.kill()

    def recorded(self, code, status):
        # pw-record may return 1 on SIGINT after delivering complete PCM.
        if self.state != "stopping" or code not in (0, 1):
            self.finish("Recording stopped. Check your input device.")
            return
        self.read_audio()
        if len(self.pcm) < 9600 or len(self.pcm) % 2:
            self.finish("Recording too short or unavailable.")
            return
        if max(map(abs, memoryview(self.pcm).cast("h")), default=0) < 100:
            self.finish("No audio detected. Check microphone mute.")
            return
        self.state = "transcribing"
        if self.ane and self.ane.enabled:
            self.ane.submit(self.pcm + bytes(9600), self.ane_final, final=True)
        else:
            self.ane_final(None)

    def ane_final(self, raw):
        if self.state != "transcribing":
            return
        if raw and raw.strip():
            self.final_result(raw, 0)
        else:
            self.stt.start(*self.engine.prepare(self.audio, self.pcm, final=True))

    def transcribed(self, code, status):
        self.final_result(bytes(self.stt.readAllStandardOutput()), code)

    def final_result(self, raw, code):
        if self.state != "transcribing":
            return
        text = self.engine.result(raw, final=True).text
        if code or not text:
            self.finish("No speech recognized. Try again.")
            return
        self.text.setPlainText(text)
        if self.words:
            tail = self.words.update(text, final=True)
            if self.words.drifted:
                self.live.cancel()
                self.copy_text()
                self.finish("Copied · the final wording changed, so the ending was not inserted")
                return
            self.state = "pasting"
            self.live.finish(tail, self.inserted)
            return
        self.copy_text()
        self.finish(self.status.text())

    def inserted(self, error, intact):
        if self.state != "pasting":
            return
        if error:
            # Insertion is incomplete. Leave the whole transcript ready to paste.
            self.copy_text()
            message = self.status.text()
            self.finish(f"Copied · {error}" if message.startswith("Copied") else message)
        else:
            self.finish("Paste sent" if intact else "Paste sent · earlier clipboard not restored")

    def copy_text(self):
        text = self.text.toPlainText().strip()
        if text:
            try:
                subprocess.run(["wl-copy"], input=text, text=True, check=True, timeout=3)
                self.status.setText("Copied · paste with Ctrl + V")
            except (OSError, subprocess.SubprocessError):
                self.status.setText("Open Show transcript from the tray and copy the text.")

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.finish("Could not launch PipeWire or Whisper.")

    def finish(self, message):
        if self.state in {"recording", "stopping", "transcribing", "pasting"}:
            cue("copied" if message.startswith(("Copied", "Paste sent")) else "error")
        self.timer.stop()
        self.live.cancel()
        if self.ane:
            self.ane.cancel()
        self.words = None
        self.pcm.clear()
        if self.temp:
            self.temp.cleanup()
            self.temp = None
        self.state = "idle"
        self.feedback(message)
        self.background = False
        if not self.portal.ready and self.paste_button.isEnabled():
            self.paste_button.setText("Enable live dictation")
        self.button.setText("Start dictation")
        self.assist.setEnabled(True)
        self.button.setEnabled(True)
        self.tray.setIcon(self.windowIcon())

    def cancel(self):
        self.state = "cancelled"
        for process in (self.rec, self.preview, self.stt, self.worker):
            if process.state() != QProcess.ProcessState.NotRunning:
                process.terminate()
                if not process.waitForFinished(1500):
                    process.kill()
                    process.waitForFinished(500)
        self.finish("Ready for dictation")
        self.text.clear()

    def hideEvent(self, event):
        if self.state != "idle":
            self.cancel()
        super().hideEvent(event)

    def quit(self):
        self.cancel()
        QApplication.quit()


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    address = str(Path(os.environ["XDG_RUNTIME_DIR"]) / "auroradive-mic")
    client = QLocalSocket()
    client.connectToServer(address)
    if client.waitForConnected(500):
        client.write(b"show" if "--show" in sys.argv else b"ping" if "--tray" in sys.argv else b"toggle")
        client.waitForBytesWritten(500)
        return
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(address):
        if client.error() != QLocalSocket.LocalSocketError.ConnectionRefusedError:
            sys.exit(server.errorString())
        QLocalServer.removeServer(address)
        if not server.listen(address):
            sys.exit(server.errorString())
    mic = Mic()

    def incoming():
        peer = server.nextPendingConnection()
        if peer.bytesAvailable() or peer.waitForReadyRead(500):
            message = bytes(peer.readAll())
            if message == b"show":
                mic.show()
            elif message == b"enable-paste" and not mic.portal.ready:
                mic.toggle_paste()
            elif message == b"toggle":
                mic.hotkey()
        peer.deleteLater()

    server.newConnection.connect(incoming)
    QTimer.singleShot(100, lambda: mic.indicate("idle"))
    app.aboutToQuit.connect(mic.cancel)
    app.aboutToQuit.connect(mic.indicator.closeWriteChannel)
    if mic.ane:
        app.aboutToQuit.connect(mic.ane.close)
    app.aboutToQuit.connect(mic.guard.close)
    app.aboutToQuit.connect(mic.portal.close)
    if "--show" in sys.argv:
        mic.show()
    elif "--tray" not in sys.argv:
        mic.hotkey()
    app.exec()


if __name__ == "__main__":
    main()
