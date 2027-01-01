"""Ask KWin which window has keyboard focus. Nothing is activated or moved.

KWin only exposes the active window to its own scripts, so each query loads a
short script, which reports over D-Bus and is unloaded again. Window titles are
never requested. A query fails closed: no answer, a locked screen, the desktop
or a panel all count as "no target".
"""
import os
from pathlib import Path
import tempfile
from uuid import uuid4

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from PyQt6.QtCore import QTimer

KWIN = "org.kde.KWin"
SCRIPTING = "org.kde.kwin.Scripting"
IFACE = "org.auroradive.Focus"
PATH = "/org/auroradive/Focus"
SCRIPT = """const w = workspace.activeWindow;
const ok = w && !w.desktopWindow && !w.dock;
callDBus("%s", "%s", "%s", "Active", "%s",
         ok ? w.internalId.toString() : "", ok ? String(w.resourceClass) : "");
"""


class _Receiver(dbus.service.Object):
    def __init__(self, bus, handler):
        super().__init__(bus, PATH)
        self._handler = handler

    @dbus.service.method(IFACE, in_signature="sss", out_signature="", sender_keyword="sender")
    def Active(self, nonce, window, app, sender=None):
        self._handler(str(nonce), str(window), str(app), sender)


class FocusGuard:
    TIMEOUT = 1000

    def __init__(self):
        self._bus = self._receiver = self._callback = None
        self._nonce = self._file = None
        self._timer = QTimer()
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: self._answer("", ""))

    def _call(self, service, path, interface, method, signature="", args=()):
        return self._bus.call_blocking(service, path, interface, method, signature, args, timeout=1)

    def query(self, callback):
        """Call back once with (window id, app class), or ("", "") without a target."""
        self.cancel()
        self._callback = callback
        try:
            if self._bus is None or not self._bus.get_is_connected():
                self._bus = dbus.SessionBus(private=True, mainloop=DBusGMainLoop())
                self._bus.set_exit_on_disconnect(False)
                self._receiver = _Receiver(self._bus, self._reply)
            self._nonce = "auroradive-" + uuid4().hex
            fd, self._file = tempfile.mkstemp(prefix="auroradive-", suffix=".js",
                                              dir=os.environ.get("XDG_RUNTIME_DIR"))
            with os.fdopen(fd, "w") as out:
                out.write(SCRIPT % (self._bus.get_unique_name(), PATH, IFACE, self._nonce))
            self._timer.start(self.TIMEOUT)
            number = self._call(KWIN, "/Scripting", SCRIPTING, "loadScript", "ss",
                                (self._file, self._nonce))
            if number < 0:
                raise RuntimeError("KWin rejected the script")
            self._call(KWIN, f"/Scripting/Script{number}", "org.kde.kwin.Script", "run")
        except (dbus.DBusException, OSError, RuntimeError, ValueError):
            self._answer("", "")

    def _reply(self, nonce, window, app, sender):
        if self._callback is None or nonce != self._nonce:
            return
        try:
            if sender != self._bus.get_name_owner(KWIN):
                return
            # KWin keeps an active window behind the lock screen.
            if self._call("org.freedesktop.ScreenSaver", "/ScreenSaver",
                          "org.freedesktop.ScreenSaver", "GetActive"):
                window = ""
        except (dbus.DBusException, RuntimeError):
            window = ""
        self._answer(window, app if window else "")

    def _answer(self, window, app):
        callback = self._callback
        self.cancel()
        if callback:
            callback(window, app)

    def cancel(self):
        self._timer.stop()
        self._callback = None
        nonce, self._nonce = self._nonce, None
        file, self._file = self._file, None
        if file:
            Path(file).unlink(missing_ok=True)
        if nonce:
            try:
                self._call(KWIN, "/Scripting", SCRIPTING, "unloadScript", "s", (nonce,))
            except (dbus.DBusException, RuntimeError):
                pass

    def close(self):
        self.cancel()
        bus, self._bus = self._bus, None
        self._receiver = None
        if bus is not None:
            bus.close()
