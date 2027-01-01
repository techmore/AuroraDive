"""No portal connection or key events. All D-Bus traffic is simulated."""
import unittest
from unittest.mock import Mock, patch

import paste


class TestPaste(unittest.TestCase):
    def setUp(self):
        self.bus = Mock()
        self.bus.get_unique_name.return_value = ":1.20"
        self.events = {}
        self.bus.add_signal_receiver.side_effect = self.subscribe
        self.bus.call_blocking.side_effect = self.send
        self.keys = []
        for target, value in (("dbus.SessionBus", Mock(return_value=self.bus)),
                              ("DBusGMainLoop", Mock()), ("QTimer", Mock())):
            patcher = patch("paste." + target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.portal = paste.PortalPaste()
        self.callback = Mock()
        self.portal.enable(self.callback)

    def subscribe(self, fn, **kwargs):
        self.events[kwargs["path"]] = fn
        return Mock()

    def send(self, service, root, interface, method, signature, args, timeout):
        if method == "NotifyKeyboardKeycode":
            self.keys.append(args[2:])
            return
        self.method = method
        self.options = args[-1]
        self.path = f"{paste.ROOT}/request/1_20/{self.options['handle_token']}"
        return self.path

    def approve(self, devices=1):
        self.assertEqual(self.method, "CreateSession")
        self.events[self.path](0, {"session_handle": "/session"})
        self.assertEqual(self.method, "SelectDevices")
        self.assertEqual(self.options["types"], 1)
        self.events[self.path](0, {})
        self.assertEqual(self.method, "Start")
        self.events[self.path](0, {"devices": devices})

    def test_approved(self):
        self.assertFalse(self.portal.paste())
        self.approve()
        self.callback.assert_called_once()
        self.assertTrue(self.callback.call_args.args[0])
        self.assertTrue(self.portal.paste())
        self.assertEqual(self.keys, [(29, 1), (47, 1), (47, 0), (29, 0)])
        self.events["/session"]({})
        self.assertFalse(self.portal.paste())
        self.bus.close.assert_called_once()

    def test_terminal_shortcut(self):
        self.approve()
        self.assertTrue(self.portal.paste(shift=True))
        self.assertEqual(self.keys, [(29, 1), (42, 1), (47, 1), (47, 0), (42, 0), (29, 0)])

    def test_denied(self):
        self.events[self.path](1, {})
        self.callback.assert_called_once()
        self.assertFalse(self.callback.call_args.args[0])
        self.assertFalse(self.portal.paste())
        self.assertEqual(self.keys, [])

    def test_missing_keyboard(self):
        self.approve(2)
        self.assertFalse(self.portal.paste())

    def test_cancel(self):
        self.portal.close()
        self.events[self.path](0, {"session_handle": "/session"})
        self.callback.assert_called_once()
        self.assertFalse(self.portal.ready)

    def test_release_after_failure(self):
        self.approve()
        def fail(*args, **kwargs):
            self.send(*args, **kwargs)
            if self.keys[-1] == (47, 1):
                raise paste.dbus.DBusException("Disconnected")
        self.bus.call_blocking.side_effect = fail
        self.assertFalse(self.portal.paste())
        self.assertEqual(self.keys[-2:], [(47, 0), (29, 0)])
        self.assertFalse(self.portal.ready)


if __name__ == "__main__":
    unittest.main()
