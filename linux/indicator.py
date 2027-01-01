"""A non-interactive mic indicator. Read states and transient UTF-8 captions."""
import os
from pathlib import Path
import sys

from PyQt6.QtCore import QSocketNotifier, QTimer
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtQml import QQmlApplicationEngine


def main():
    app = QGuiApplication(["AuroraDive"])
    app.setQuitOnLastWindowClosed(False)
    engine = QQmlApplicationEngine()
    engine.load(str(Path(__file__).with_suffix(".qml").resolve()))
    if not engine.rootObjects():
        sys.exit("Could not load AuroraDive indicator")
    window = engine.rootObjects()[0]
    dismiss = QTimer()
    dismiss.setSingleShot(True)
    dismiss.timeout.connect(lambda: window.setProperty("phase", "idle"))
    pending = b""

    def receive():
        nonlocal pending
        chunk = os.read(0, 4096)
        if not chunk:
            reader.setEnabled(False)
            app.quit()
            return
        *lines, pending = (pending + chunk).split(b"\n")
        if len(pending) > 408:
            pending = b"partial " + pending[-400:] if pending.startswith(b"partial ") else b"?"
        for line in lines:
            if line.startswith(b"partial "):
                if window.property("phase") == "listening":
                    tail = line[8:][-400:].decode("utf-8", errors="ignore")
                    window.setProperty("caption", " ".join(tail.split()))
                continue
            state = line.strip()
            if state not in (b"listening", b"working", b"copied", b"pasted", b"error", b"idle"):
                continue
            dismiss.stop()
            window.setProperty("caption", "")
            window.setProperty("phase", state.decode("ascii"))
            if state in (b"copied", b"pasted", b"error"):
                dismiss.start(1800)

    reader = QSocketNotifier(0, QSocketNotifier.Type.Read)
    reader.activated.connect(receive)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
