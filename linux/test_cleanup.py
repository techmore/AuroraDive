import unittest

from cleanup import polish


class CleanupTests(unittest.TestCase):
    def test_prose(self):
        for raw, expected in [
            ("hello ,world !  how are you ?", "Hello, world! How are you?"),
            ("we agree.   let's go", "We agree. Let's go"),
            ("hello, new line, next", "Hello\nNext"),
            ("first. New paragraph. second", "First.\n\nSecond"),
            ("this is a new line of work", "This is a new line of work"),
            ("new paragraph style", "New paragraph style"),
            ("hello\n\nworld", "Hello\n\nWorld"),
            ("iPhone and NASA use KDE", "iPhone and NASA use KDE"),
            ("hello Dr. de Silva", "Hello Dr. de Silva"),
            ("we paid 1,200 at 12:30", "We paid 1,200 at 12:30"),
        ]:
            with self.subTest(raw=raw):
                self.assertEqual(polish(raw), expected)
                self.assertEqual(polish(expected), expected)

    def test_literals(self):
        for text in ("", "  untouched", "git status -sb", "print('hello,world')",
                     "https://example.org/Case?q=1", "visit foo.io", "v1.2.3 at 3.14",
                     "a@b.net", "x = 1", "write a,b", "circle new line",
                     "what apps are open?", "stop!", "list apps", "iOS",
                     'call it "new line"', "```\nhello,world\n```"):
            with self.subTest(text=text):
                self.assertEqual(polish(text), text)


if __name__ == "__main__":
    unittest.main()
