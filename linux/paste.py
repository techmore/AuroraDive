"""Opt-in desktop portal keyboard access for a single running AuroraDive.

Construct PortalPaste after QApplication, then enable(callback) from an
explicit user action. Requires dbus-python and dbus.mainloop.glib. Call
paste() only after a successful clipboard write and a focus check (see live.py).
It never reads the clipboard, focuses an app or presses Enter.
The portal grants keyboard access, not a paste-only permission. No restore
token is requested. Call close() on opt-out and before QApplication exits.
"""
from uuid import uuid4

import dbus
from dbus.mainloop.glib import DBusGMainLoop
from PyQt6.QtCore import QTimer

SERVICE = "org.freedesktop.portal.Desktop"
ROOT = "/org/freedesktop/portal/desktop"
REMOTE = "org.freedesktop.portal.RemoteDesktop"
REQUEST = "org.freedesktop.portal.Request"
SESSION = "org.freedesktop.portal.Session"


class PortalPaste:
    def __init__(self):
        self._bus = self._session = self._callback = None
        self._approved = False
        self._timer = QTimer()
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: self._end("Keyboard permission timed out."))

    @property
    def ready(self):
        return self._approved and self._bus is not None and self._bus.get_is_connected()

    def enable(self, callback):
        if self.ready:
            callback(True, "Live dictation enabled.")
            return
        if self._callback:
            callback(False, "Keyboard permission is already pending.")
            return
        self.close()
        self._callback = callback
        try:
            self._bus = dbus.SessionBus(private=True, mainloop=DBusGMainLoop())
            self._bus.set_exit_on_disconnect(False)
            self._timer.start(600000)
            self._request("CreateSession", "", (), session_handle_token="ad" + uuid4().hex)
        except (dbus.DBusException, RuntimeError, ValueError):
            self._end("Desktop keyboard portal unavailable.")

    def _call(self, method, signature, args):
        return self._bus.call_blocking(SERVICE, ROOT, REMOTE, method, signature, args, timeout=3)

    def _request(self, method, signature, args, **options):
        bus = self._bus
        token = "ad" + uuid4().hex
        sender = bus.get_unique_name()[1:].replace(".", "_")
        path = f"{ROOT}/request/{sender}/{token}"

        def response(code, results):
            if self._bus is not bus or self._callback is None:
                return
            match.remove()
            if code:
                self._end("Keyboard permission declined or unavailable.")
                return
            try:
                if method == "CreateSession":
                    self._session = dbus.ObjectPath(results["session_handle"])
                    bus.add_signal_receiver(
                        lambda *_: self._end("Session closed.") if self._bus is bus else None,
                        signal_name="Closed", dbus_interface=SESSION,
                        bus_name=SERVICE, path=self._session)
                    self._request("SelectDevices", "o", (self._session,), types=dbus.UInt32(1))
                elif method == "SelectDevices":
                    self._request("Start", "os", (self._session, ""))
                elif int(results.get("devices", 0)) & 1:
                    self._timer.stop()
                    self._approved = True
                    callback, self._callback = self._callback, None
                    callback(True, "Live dictation enabled.")
                else:
                    self._end("Keyboard access was not granted.")
            except (dbus.DBusException, RuntimeError, ValueError, KeyError, TypeError):
                self._end("Desktop keyboard request failed.")

        # Subscribe before making the call so an immediate response is not lost.
        match = bus.add_signal_receiver(response, signal_name="Response",
                                        dbus_interface=REQUEST, bus_name=SERVICE, path=path)
        handle = self._call(method, signature + "a{sv}", (*args, dict(options, handle_token=token)))
        if handle != path:
            self._end("Unexpected portal request handle.")

    def paste(self, *, shift=False):
        """Return whether Ctrl+V was dispatched. The app may ignore the shortcut.

        Terminals need shift=True for Ctrl+Shift+V.
        """
        if not self.ready:
            return False

        def key(code, pressed):
            self._call("NotifyKeyboardKeycode", "oa{sv}iu", (self._session, {}, code, pressed))

        try:
            try:
                key(29, 1)  # Linux KEY_LEFTCTRL
                try:
                    if shift:
                        key(42, 1)  # Linux KEY_LEFTSHIFT
                    try:
                        key(47, 1)  # Linux KEY_V
                    finally:
                        key(47, 0)
                finally:
                    if shift:
                        key(42, 0)
            finally:
                key(29, 0)
        except (dbus.DBusException, RuntimeError):
            self._end("Keyboard session interrupted.")
            return False
        return True

    def _end(self, message):
        self._timer.stop()
        self._approved = False
        self._session = None
        bus, self._bus = self._bus, None
        callback, self._callback = self._callback, None
        # The session and any pending requests are tied to this private sender.
        if bus is not None:
            bus.close()
        if callback:
            callback(False, message)

    def close(self):
        self._end("Live dictation disabled.")
