import unittest
from unittest.mock import patch
import apps
import voice


class VoiceTests(unittest.TestCase):
    def test_read_only(self):
        self.assertEqual(voice.answer("Click send"), (voice.HELP, False))
        self.assertTrue(voice.answer("Stop!")[1])

    def test_apps(self):
        reply = {"content": [{"text": 'Apps: [{"app":"Kate","title":"private"},{"app":"Kate"},{"app":"kwin"}]'}]}
        self.assertEqual(apps.names(reply), ["Kate"])
        with patch("apps.visible", return_value=["Kate"]):
            self.assertEqual(voice.answer("What apps are open?"), ("I see Kate.", False))

    def test_mark(self):
        with patch("point.point") as mark:
            voice.answer("Circle Save As.")
            mark.assert_called_once_with("Save As")
        with patch("guide.run") as run:
            voice.answer("Write Hello")
            self.assertEqual(run.call_args.args[1], "Hello")


if __name__ == "__main__":
    unittest.main()
