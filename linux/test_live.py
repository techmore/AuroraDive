"""Live insertion with a simulated desktop. No clipboard, portal or key events."""
import os
import subprocess
import unittest
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import focus
import live
import mic as mic_module
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])


class Desktop:
    """A clipboard, focused window and field contents shared by the fakes."""

    def __init__(self):
        self.clipboard, self.saved, self.held = "user data", None, False
        self.window, self.app = "{one}", "org.kde.kate"
        self.fields, self.shifts = {}, []
        self.ready = self.works = True
        self.waiting = None
        self.defer = False

    # Clipboard
    def put(self, text):
        if not self.held:
            self.saved = self.clipboard
        self.clipboard, self.held = text, True
        return True

    def restore(self):
        if self.held:
            self.clipboard, self.held = self.saved, False
        return True

    # Focus guard
    def query(self, callback):
        if self.defer:
            self.waiting = callback
        else:
            callback(self.window, self.app)

    def cancel(self):
        self.waiting = None

    # Portal
    def paste(self, *, shift=False):
        self.shifts.append(shift)
        if self.works:
            self.fields[self.window] = self.fields.get(self.window, "") + self.clipboard
        return self.works

    def close(self):
        pass


class LiveInsertTests(unittest.TestCase):
    def setUp(self):
        self.d = Desktop()
        with patch("live.QTimer"):
            self.live = live.LiveInsert(self.d, self.d, self.d)
        self.done = Mock()
        sleeper = patch("live.time.sleep")
        self.sleep = sleeper.start()
        self.addCleanup(sleeper.stop)

    def test_chunks_are_serialized_and_clipboard_returns(self):
        self.live.start()
        self.live.append("Hello")
        self.live.append(", my")
        self.live.append(" good")
        self.assertEqual(self.d.fields, {"{one}": "Hello"})
        self.assertEqual(self.d.clipboard, "Hello")  # Not replaced before settling.
        self.live._settled()
        self.assertEqual(self.d.fields, {"{one}": "Hello, my good"})
        self.live.finish(" friend.", self.done)
        self.live._settled()
        self.done.assert_not_called()
        self.live._settled()
        self.assertEqual(self.d.fields, {"{one}": "Hello, my good friend."})
        self.done.assert_called_once_with("", True)
        self.assertEqual(self.d.clipboard, "user data")

    def test_focus_change_latches(self):
        self.live.start()
        self.live.append("Hello")
        self.live._settled()
        self.d.window = "{two}"
        self.live.append(" secret")
        self.assertEqual(self.d.clipboard, "user data")
        self.d.window = "{one}"  # Coming back does not resume mid-sentence.
        self.live.append(" more")
        self.live.finish(" end", self.done)
        self.done.assert_called_once_with("Focus moved", True)
        self.assertEqual(self.d.fields, {"{one}": "Hello"})

    def test_no_target(self):
        self.d.window = ""
        self.live.start()
        self.live.finish("Hello", self.done)
        self.assertTrue(self.done.call_args.args[0])
        self.assertEqual(self.d.fields, {})
        self.assertEqual(self.d.clipboard, "user data")

    def test_words_wait_for_the_target(self):
        self.d.defer = True
        self.live.start()
        self.live.append("Hello")
        self.assertEqual(self.d.clipboard, "user data")
        self.d.defer = False
        self.d.waiting("{one}", "org.kde.kate")
        self.assertEqual(self.d.fields, {"{one}": "Hello"})

    def test_terminal(self):
        self.d.app = "org.kde.konsole"
        self.live.start()
        self.live.append("one\ntwo\x1b")
        self.assertEqual(self.d.fields, {"{one}": "one two "})
        self.assertEqual(self.d.shifts, [True])

    def test_portal_failure(self):
        self.d.works = False
        self.live.start()
        self.live.append("Hello")
        self.live.finish(" end", self.done)
        self.live._settled()
        self.done.assert_called_once_with("Keyboard access ended", True)
        self.assertEqual(len(self.d.shifts), 1)
        self.assertEqual(self.d.clipboard, "user data")

    def test_cancel_waits_for_paste_in_flight(self):
        self.live.start()
        self.live.append("Hello")
        self.sleep.side_effect = lambda _: self.assertEqual(self.d.clipboard, "Hello")
        self.live.cancel()
        self.sleep.assert_called_once()
        self.assertEqual(self.d.clipboard, "user data")
        self.live.append(" more")
        self.assertEqual(self.d.fields, {"{one}": "Hello"})


class ClipboardTests(unittest.TestCase):
    """Simulates wl-copy and wl-paste, including ownership by foreground wl-copy."""

    def setUp(self):
        self.data = {"text/plain": b"before"}
        self.owner = None
        self.reads = []
        for name, fake in (("run", self.run_), ("Popen", self.popen)):
            patcher = patch("live.subprocess." + name, side_effect=fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.clip = live.Clipboard()

    def own(self, data):
        if self.owner:
            self.owner.poll.return_value = 0
        self.owner, self.data = None, data

    def popen(self, args, **kwargs):
        proc = Mock()
        proc.poll.return_value = None
        proc.stdin = Mock(__enter__=lambda s: s, __exit__=lambda *a: None)

        def write(data):
            self.own({args[args.index("--type") + 1]: data, live.SECRET: b"secret"})
            self.owner = proc
        proc.stdin.write = write
        self.assertIn("--sensitive", args)
        return proc

    def run_(self, args, input=None, **kwargs):
        if args[0] == "wl-copy":
            self.own({} if "--clear" in args else {args[2]: input})
            return subprocess.CompletedProcess(args, 0)
        if "--list-types" in args:
            if not self.data:
                return subprocess.CompletedProcess(args, 1, b"", b"Nothing is copied\n")
            return subprocess.CompletedProcess(args, 0, "\n".join(self.data).encode(), b"")
        kind = args[args.index("--type") + 1]
        self.reads.append(self.data.get(kind))
        return subprocess.CompletedProcess(args, 0 if kind in self.data else 1,
                                           self.data.get(kind, b""), b"")

    def test_round_trip(self):
        for before in ({"text/plain": b"before\n"}, {"image/png": b"\x89PNG"},
                       {"text/plain": b"/a", "text/uri-list": b"file:///a"}, {}):
            with self.subTest(before=before):
                self.own(dict(before))
                self.assertTrue(self.clip.put("one"))
                self.assertTrue(self.clip.put(" two"))
                self.assertTrue(self.clip.restore())
                kept = "text/uri-list" if "text/uri-list" in before else next(iter(before), None)
                self.assertEqual(self.data, {kept: before[kept]} if before else {})

    def test_delayed_owner_exit(self):
        self.clip.put("one")
        self.data = {"text/plain": b"newer"}
        self.assertTrue(self.clip.restore())
        self.assertEqual(self.data, {"text/plain": b"newer"})

    def test_newer_copy_wins(self):
        self.clip.put("one")
        self.own({"text/plain": b"newer"})
        self.assertTrue(self.clip.restore())
        self.assertEqual(self.data, {"text/plain": b"newer"})

    def test_copy_between_chunks_becomes_the_saved_one(self):
        self.clip.put("one")
        self.own({"text/plain": b"newer"})
        self.clip.put(" two")
        self.clip.restore()
        self.assertEqual(self.data, {"text/plain": b"newer"})

    def test_password_is_not_read(self):
        self.own({"text/plain": b"hunter2", live.SECRET: b"secret"})
        self.assertTrue(self.clip.put("one"))
        self.assertNotIn(b"hunter2", self.reads)
        self.assertFalse(self.clip.restore())
        self.assertEqual(self.data, {})


class FocusGuardTests(unittest.TestCase):
    def setUp(self):
        self.bus = Mock()
        self.bus.get_unique_name.return_value = ":1.9"
        self.bus.get_name_owner.return_value = ":1.2"
        self.bus.call_blocking.side_effect = self.call
        self.calls, self.locked, self.script = [], False, ""
        for target, value in (("dbus.SessionBus", Mock(return_value=self.bus)),
                              ("DBusGMainLoop", Mock()), ("QTimer", Mock()), ("_Receiver", Mock())):
            patcher = patch("focus." + target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.guard = focus.FocusGuard()
        self.callback = Mock()

    def call(self, service, path, interface, method, signature, args, timeout):
        self.calls.append(method)
        if method == "loadScript":
            self.file = args[0]
            with open(args[0]) as script:
                self.script = script.read()
            return 3
        return self.locked if method == "GetActive" else None

    def reply(self, sender=":1.2", nonce=None):
        self.guard._reply(nonce or self.guard._nonce, "{one}", "kate", sender)

    def test_reply_and_cleanup(self):
        self.guard.query(self.callback)
        nonce = self.guard._nonce
        self.assertIn(nonce, self.script)
        self.assertNotIn("caption", self.script)
        self.reply(nonce="other")
        self.reply(sender=":1.66")
        self.callback.assert_not_called()
        self.reply()
        self.callback.assert_called_once_with("{one}", "kate")
        self.assertEqual(self.calls[-1], "unloadScript")
        self.assertFalse(os.path.exists(self.file))
        self.guard._reply(nonce, "{two}", "kate", ":1.2")
        self.callback.assert_called_once()

    def test_fails_closed(self):
        self.locked = True
        self.guard.query(self.callback)
        self.reply()
        self.callback.assert_called_once_with("", "")
        self.bus.call_blocking.side_effect = focus.dbus.DBusException("gone")
        self.guard.query(self.callback)
        self.assertEqual(self.callback.call_args_list[1].args, ("", ""))


class MicTests(unittest.TestCase):
    """Drive the recording lifecycle without a recorder or recognizer process."""

    def setUp(self):
        self.d = Desktop()
        for target, value in (("PortalPaste", lambda: self.d), ("FocusGuard", lambda: self.d)):
            patcher = patch("mic." + target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.mic = mic_module.Mic()
        self.mic.live.clipboard = self.d
        self.mic.rec = Mock(**{"processId.return_value": 0})
        self.mic.indicator = Mock()
        self.phases = []
        self.mic.indicate = self.phases.append
        patcher = patch("mic.subprocess.run", side_effect=self.copy)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch("mic.CACHE", Mock(__truediv__=lambda *a: Mock()))
        patcher.start()
        self.addCleanup(patcher.stop)

    def copy(self, args, input, **kwargs):
        self.assertEqual(args, ["wl-copy"])
        self.d.clipboard, self.d.held = input, False

    def draft(self, text):
        self.mic.preview = Mock(**{"readAllStandardOutput.return_value": text.encode()})
        self.mic.preview_ready(0, None)
        self.settle()

    def settle(self):
        if self.mic.live.timer.isActive():
            self.mic.live.timer.stop()
            self.mic.live._settled()

    def final(self, text):
        self.mic.state = "transcribing"
        self.mic.stt = Mock(**{"readAllStandardOutput.return_value": text.encode()})
        self.mic.transcribed(0, None)
        self.settle()
        self.assertEqual(self.mic.state, "idle")
        self.assertIsNone(self.mic.words)

    def test_live(self):
        self.mic.hotkey()
        self.draft("hello there my")
        self.draft("hello there my friend")
        self.assertEqual(self.d.fields, {"{one}": "hello there my"})
        self.final("Hello there my friend.")
        self.assertEqual(self.d.fields, {"{one}": "hello there my friend."})
        self.assertEqual(self.d.clipboard, "user data")
        self.mic.indicator.write.assert_not_called()  # No transcript on the indicator.
        self.assertEqual(self.phases, ["listening", "pasted"])

    def test_focus_moved_leaves_full_transcript(self):
        self.mic.hotkey()
        self.draft("hello there my")
        self.draft("hello there my friend")
        self.d.window = "{two}"
        self.final("Hello there my friend.")
        self.assertEqual(self.d.fields, {"{one}": "hello there my"})
        self.assertEqual(self.d.clipboard, "Hello there my friend.")
        self.assertEqual(self.phases[-1], "copied")

    def test_drift_never_edits(self):
        self.mic.hotkey()
        self.draft("hello there my")
        self.draft("hello there my friend")
        self.final("Hello their my friend.")
        self.assertEqual(self.d.fields, {"{one}": "hello there my"})
        self.assertEqual(self.d.clipboard, "Hello their my friend.")

    def test_without_permission(self):
        self.d.ready = False
        self.mic.hotkey()
        self.draft("hello there")
        self.mic.indicator.write.assert_called_once_with(b"partial hello there\n")
        self.final("Hello there.")
        self.assertEqual(self.d.fields, {})
        self.assertEqual(self.d.clipboard, "Hello there.")

    def test_cancel_restores(self):
        self.mic.hotkey()
        self.draft("hello there my")
        self.draft("hello there my friend")
        for name in ("rec", "stt", "preview", "worker"):
            setattr(self.mic, name, Mock())
            getattr(self.mic, name).state.return_value = mic_module.QProcess.ProcessState.NotRunning
        self.mic.cancel()
        self.assertEqual(self.d.clipboard, "user data")
        self.assertEqual(self.mic.state, "idle")


if __name__ == "__main__":
    unittest.main()
