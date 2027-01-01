"""Pass the actual QScreen to LayerShellQt, which rejects QQuickScreenInfo."""
from pathlib import Path
import sys
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtQml import QQmlApplicationEngine

app = QGuiApplication(["AuroraDive"])
target, ring, message = sys.argv[1:]
matches = [screen for screen in app.screens() if screen.name() == target]
if target != "@active" and len(matches) != 1:
    sys.exit("Display unavailable")
engine = QQmlApplicationEngine()
engine.rootContext().setContextProperty("outputScreen", matches[0] if matches else None)
engine.rootContext().setContextProperty("overlayRing", ring)
engine.rootContext().setContextProperty("overlayMessage", message)
engine.load(str(Path(__file__).with_suffix(".qml").resolve()))
if not engine.rootObjects():
    sys.exit("Could not load AuroraDive overlay")
sys.exit(app.exec())
