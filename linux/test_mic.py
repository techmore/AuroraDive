"""Exercise the Qt dictation lifecycle with a private PipeWire loopback."""
import os
from pathlib import Path
import subprocess
import sys

from PyQt6.QtCore import QTimer
from mic import QApplication, Mic

tmp = Path(os.environ["AD_TEST"])
app = QApplication([])
app.setQuitOnLastWindowClosed(False)
mic = Mic()
drafts = []
mic.text.textChanged.connect(lambda: drafts.append(mic.text.toPlainText()) if mic.state == "recording" and mic.text.toPlainText() else None)


def play():
    global player
    player = subprocess.Popen(["pw-play", "--target=ad-test-in-" + os.environ["AD_PID"],
                    tmp / "test.wav"])
    QTimer.singleShot(2400, mic.toggle)


def check():
    if mic.state != "idle":
        return
    print(mic.status.text(), mic.text.toPlainText())
    assert mic.temp is None
    print("Live previews:",len(drafts))
    if mic.ane:
        assert mic.ane.enabled and mic.ane.seq >= 3
    assert drafts and player.wait(timeout=1) == 0
    assert "apps" in (tmp / "copied").read_text().lower()
    timer.stop()
    mic.toggle()
    QTimer.singleShot(300, cancel)


def cancel():
    mic.hide()
    assert mic.state == "idle" and mic.temp is None and not mic.text.toPlainText()
    app.quit()


timer = QTimer()
timer.timeout.connect(check)
def begin():
    if mic.ane:
        assert mic.ane.enabled
        if mic.ane.callback:
            QTimer.singleShot(100, begin)
            return
    mic.toggle()
    timer.start(150)
    QTimer.singleShot(650, play)

if mic.ane:
    app.aboutToQuit.connect(mic.ane.close)
QTimer.singleShot(0, begin)
sys.exit(app.exec())
