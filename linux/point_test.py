"""Synthetic screenshots only. No Spectacle capture or real overlay."""
import json
import unittest
from unittest.mock import patch
import point


class PointTests(unittest.TestCase):
    def test_mixed_scales(self):
        outputs = []
        for name, w, h, scale in [("HDMI-A-1", 3840, 2160, 1.25), ("eDP-1", 3024, 1964, 2)]:
            outputs.append(dict(name=name, connected=True, enabled=True, currentModeId="1",
                                rotation=1, scale=scale, modes=[dict(id="1", size=dict(width=w, height=h))]))
        run = point.run
        for output in outputs:
            calls = []

            def fake(*args):
                if args[0] == "kscreen-doctor":
                    return json.dumps({"outputs": outputs})
                if args[0] == "spectacle":
                    size = output["modes"][0]["size"]
                    return run("magick", "-size", "{width}x{height}".format(**size), "xc:white",
                               "-font", run("fc-match", "-f", "%{file}", "sans"), "-pointsize", "60",
                               "-gravity", "center", "-annotate", "0", "Star", args[-1])
                if args[0] == "magick":
                    return run(*args)
                calls.append(args)

            with patch.object(point, "run", fake):
                point.point("Star")
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][1:4], ("--screen", output["name"], "--ring"))
            x, y, w, h = map(int, calls[0][4:8])
            size = output["modes"][0]["size"]
            self.assertAlmostEqual(x + w/2, size["width"]/output["scale"]/2, delta=10)
            self.assertAlmostEqual(y + h/2, size["height"]/output["scale"]/2, delta=10)

    def test_ambiguous(self):
        screens = {"one": (3840, 2160, 2), "two": (1920, 1080, 1)}
        for size in ((1920, 1080), (1, 1)):
            with self.assertRaises(SystemExit):
                point.match_screen(screens, size)

    def test_fractional(self):
        self.assertEqual(point.map_box((11, 13, 100, 222), (3840, 2160), (3072, 1728)),
                         (8, 10, 72, 168))


if __name__ == "__main__":
    unittest.main()
