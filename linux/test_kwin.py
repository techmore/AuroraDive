"""Check focus and clipboard handling in a private, windowless KWin. Run ./test-focus."""
import os
import subprocess
import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QLineEdit

from focus import FocusGuard
from live import Clipboard

assert os.environ.get("AD_NESTED") == "1", "Run ./test-focus"
app = QApplication(["ad-test"])
app.setDesktopFileName("ad-test")
guard, seen = FocusGuard(), []
windows = []


def show():
    window = QLineEdit()
    window.show()
    windows.append(window)


def ask():
    guard.query(lambda *answer: (seen.append(answer), print("focus:", answer, flush=True)))


def clipboard():
    def read():
        return subprocess.run(["wl-paste", "-n"], capture_output=True, timeout=2).stdout

    clip = Clipboard()
    subprocess.run(["wl-copy", "before"], check=True)
    assert clip.put("one") and clip.put(" two") and read() == b" two"
    assert clip.restore() and read() == b"before"
    assert clip.put("one")
    subprocess.run(["wl-copy", "newer"], check=True)
    assert clip.restore() and read() == b"newer"
    subprocess.run(["wl-copy", "--clear"], check=True)
    assert clip.put("one") and clip.restore() and read() == b""
    subprocess.run(["wl-copy", "--sensitive", "password"], check=True)
    assert clip.put("one") and not clip.restore() and read() == b""
    print("clipboard: ok", flush=True)


def check():
    nothing, first, second, again = seen
    assert nothing == ("", "")
    assert first[0] and second[0] and first[0] != second[0]
    assert again == first and first[1]
    clipboard()
    assert not [f for f in os.listdir(os.environ["XDG_RUNTIME_DIR"]) if f.endswith(".js")]
    guard.close()
    app.exit(0)


def failed(*error):
    sys.__excepthook__(*error)
    app.exit(1)


sys.excepthook = failed
app.setQuitOnLastWindowClosed(False)
for delay, step in ((300, ask), (900, show), (1900, ask), (2500, show), (3500, ask),
                    (4100, lambda: windows[1].close()), (5100, ask), (6300, check)):
    QTimer.singleShot(delay, step)
QTimer.singleShot(20000, lambda: app.exit(2))
sys.exit(app.exec())
