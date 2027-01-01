"""Insert confirmed speech into one window while recording continues.

Text only ever goes in at the cursor. Nothing already sent is corrected, selected or deleted.
Each insertion is a clipboard write, a focus check, then a paste shortcut. The
first problem stops insertion for the rest of the recording.
"""
import subprocess
import time

from PyQt6.QtCore import QTimer

# Terminals use Ctrl+Shift+V. Line breaks could run commands there, so flatten them.
TERMINALS = {"org.kde.konsole", "konsole", "org.kde.yakuake", "yakuake", "alacritty",
             "kitty", "foot", "com.mitchellh.ghostty", "org.wezfurlong.wezterm"}
SECRET = "x-kde-passwordManagerHint"
# A single format can be restored. Files first, so a file copy stays a file copy.
FORMATS = ("text/uri-list", "text/plain;charset=utf-8", "UTF8_STRING", "text/plain", "image/png")
LIMIT = 16 << 20


class Clipboard:
    """Borrow the clipboard for short text, then give back what was there."""

    def __init__(self):
        self._owner = None  # Foreground wl-copy. It exits when another app copies.
        self._saved = None  # (type, data), () when empty, None when not restorable.

    @property
    def _held(self):
        if self._owner is None or self._owner.poll() is not None:
            return False
        # A newer selection can arrive before wl-copy has processed cancellation.
        # Check its MIME hint without reading the new clipboard contents.
        try:
            types = self._read("--list-types").stdout.splitlines()
            return SECRET.encode() in types and self._owner.poll() is None
        except (OSError, subprocess.SubprocessError):
            return False

    def _read(self, *args):
        return subprocess.run(["wl-paste", *args], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=1)

    def _snapshot(self):
        try:
            listing = self._read("--list-types")
            if listing.returncode:
                return () if b"Nothing is copied" in listing.stderr else None
            types = listing.stdout.decode(errors="replace").split("\n")
            if SECRET in types:
                return None
            kind = next((kind for kind in FORMATS if kind in types), None)
            if kind is None:
                return None
            data = self._read("--no-newline", "--type", kind)
            if data.returncode or len(data.stdout) > LIMIT:
                return None
            return kind, data.stdout
        except (OSError, subprocess.SubprocessError):
            return None

    def put(self, text):
        """Return whether the clipboard verifiably holds text."""
        if not self._held:
            self._saved = self._snapshot()
        data = text.encode()
        try:
            # The hint keeps fragments out of Klipper's history.
            owner = subprocess.Popen(
                ["wl-copy", "--foreground", "--sensitive", "--type", "text/plain;charset=utf-8"],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            previous, self._owner = self._owner, owner
            with owner.stdin as pipe:
                pipe.write(data)
            for _ in range(20):
                if owner.poll() is not None:
                    return False
                seen = self._read("--no-newline", "--type", "text/plain;charset=utf-8")
                if seen.returncode == 0 and seen.stdout == data:
                    if previous:
                        previous.wait(timeout=1)
                    return True
                time.sleep(.02)
        except (OSError, subprocess.SubprocessError):
            pass
        return False

    def restore(self):
        """Return whether the user's clipboard is intact. Never undo a newer copy."""
        saved, self._saved = self._saved, None
        owner, held = self._owner, self._held
        self._owner = None
        if not held:
            return True
        try:
            if saved:
                subprocess.run(["wl-copy", "--type", saved[0]], input=saved[1],
                               check=True, timeout=3)
            else:
                subprocess.run(["wl-copy", "--clear"], check=True, timeout=3)
            owner.wait(timeout=1)
            return saved is not None
        except (OSError, subprocess.SubprocessError):
            if owner.poll() is None:
                owner.terminate()
            return False


class LiveInsert:
    SETTLE = 600  # Milliseconds for the app to read the clipboard before it changes.

    def __init__(self, portal, guard, clipboard=None):
        self.portal, self.guard = portal, guard
        self.clipboard = clipboard or Clipboard()
        self.timer = QTimer()
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._settled)
        self._reset()

    def _reset(self):
        self.error = "Live insertion is off"
        self._target = self._app = self._pending = ""
        self._busy = self._settling = False
        self._done = None

    def start(self):
        """Remember the window that has focus now. Text can only go there."""
        self.cancel()
        self.error = ""
        self._busy = True
        self.guard.query(self._captured)

    def _captured(self, window, app):
        self._busy = False
        if not window:
            self._halt("No text window was focused")
            return
        self._target, self._app = window, app.casefold()
        self._pump()

    def append(self, text):
        if not self.error:
            self._pending += text
            self._pump()

    def finish(self, text, done):
        """Insert the tail, then call done(error, clipboard_intact)."""
        self._done = done
        self.append(text)
        if self._done:
            self._pump()

    def _pump(self):
        if self._busy:
            return
        if self.error or not self._pending:
            if self._done:
                done, self._done = self._done, None
                done(self.error, self.clipboard.restore())
            return
        text, self._pending = self._pending, ""
        if self._app in TERMINALS:
            text = "".join(c if c.isprintable() else " " for c in text)
        self._busy = True
        if self.clipboard.put(text):
            # Check focus last to leave the smallest gap before the shortcut.
            self.guard.query(self._checked)
        else:
            self._halt("The clipboard was unavailable")

    def _checked(self, window, app):
        if window != self._target:
            self._halt("Focus moved")
            return
        # Even a failed shortcut may have reached the app, so let it settle.
        self._settling = True
        if not self.portal.paste(shift=self._app in TERMINALS):
            self.error = "Keyboard access ended"
            self._pending = ""
        self.timer.start(self.SETTLE)

    def _settled(self):
        self._busy = self._settling = False
        if self.error:
            self._halt(self.error)
        else:
            self._pump()

    def _halt(self, error):
        self.error = error
        self._pending = ""
        self._busy = False
        if self._done:
            self._pump()
        else:
            self.clipboard.restore()

    def cancel(self):
        """Stop now. Wait out a paste in flight so the app cannot read the old clipboard."""
        self._done = None
        self.guard.cancel()
        self.timer.stop()
        if self._settling:
            time.sleep(self.SETTLE / 1000)
        self.clipboard.restore()
        self._reset()
