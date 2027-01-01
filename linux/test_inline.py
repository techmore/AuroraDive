import unittest
from inline import StableWords


class StableWordTests(unittest.TestCase):
    def setUp(self):
        self.s = StableWords()

    def test_correction_and_punctuation(self):
        self.assertEqual(self.s.update("Hello there"), "")
        self.assertEqual(self.s.update("Hello my friend"), "Hello")
        self.assertEqual(self.s.update("hello, my friend."), ", my")
        self.assertEqual(self.s.update("Hello, my friend!", final=True), " friend!")
        self.assertEqual(self.s.update("Hello, my friend!", final=True), "")

    def test_rolling(self):
        outputs = [self.s.update(t) for t in (
            "one two three four five six", "one two three four five six seven",
            "three four five six seven eight", "four five six seven eight nine")]
        outputs.append(self.s.update("One two three four five six seven eight nine.", final=True))
        self.assertEqual("".join(outputs), "one two three four five six seven eight nine.")

    def test_drift(self):
        self.s.update("a red door")
        self.assertEqual(self.s.update("a red door"), "a red")
        self.assertEqual(self.s.update("a blue door"), "")
        self.assertEqual(self.s.update("a blue door", final=True), "")
        self.assertTrue(self.s.drifted)

    def test_ambiguous_repetition(self):
        self.s.update("start go go go go go end")
        self.s.update("start go go go go go end")
        self.assertEqual(self.s.update("go go go go go end now"), "")
        self.assertEqual(self.s.update("go go go go go end now"), "")

    def test_short(self):
        self.assertEqual(self.s.update("Yes"), "")
        self.assertEqual(self.s.update("Yes"), "")
        self.assertEqual(self.s.update("Yes.", final=True), "Yes.")


if __name__ == "__main__":
    unittest.main()
