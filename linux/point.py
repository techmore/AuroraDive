"""Mark one label on the monitor captured by KDE Spectacle."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import tempfile

from guide import locate, run


def layout():
    screens = {}
    for output in json.loads(run("kscreen-doctor", "-j"))["outputs"]:
        if not output["enabled"] or not output["connected"]:
            continue
        mode = next((m for m in output["modes"] if m["id"] == output["currentModeId"]), None)
        if not mode or output["rotation"] not in (1, 2, 4, 8) or output["scale"] <= 0:
            raise SystemExit("Unsupported display configuration.")
        width, height = mode["size"]["width"], mode["size"]["height"]
        if output["rotation"] in (2, 8):
            width, height = height, width
        screens[output["name"]] = width, height, output["scale"]
    return screens


def match_screen(screens, size):
    candidates = []
    for name, (width, height, scale) in screens.items():
        logical = round(width / scale), round(height / scale)
        if size in ((width, height), logical):
            candidates.append((name, logical))
    if len(candidates) != 1:
        raise SystemExit("Cannot uniquely match this capture to a monitor. Use the region guide.")
    return candidates[0]


def map_box(box, size, logical):
    x, y, right, bottom = box
    if not (0 <= x < right <= size[0] and 0 <= y < bottom <= size[1]):
        raise SystemExit("Invalid OCR bounds.")
    sx, sy = logical[0] / size[0], logical[1] / size[1]
    left, top = math.floor(x * sx), math.floor(y * sy)
    return left, top, math.ceil(right * sx) - left, math.ceil(bottom * sy) - top


def point(label):
    screens = layout()
    with tempfile.TemporaryDirectory() as folder:
        image = Path(folder) / "monitor.png"
        run("spectacle", "-b", "-n", "-m", "-o", image)
        size = tuple(map(int, run("magick", "identify", "-format", "%w %h", image).split()))
        name, logical = match_screen(screens, size)
        bounds = map_box(locate(image, label), size, logical)
    if screens != layout():
        raise SystemExit("Display configuration changed. Try again.")
    run(Path(__file__).with_name("overlay"), "--screen", name, "--ring", *map(str, bounds), label)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    args = parser.parse_args()
    if not args.label.strip():
        parser.error("Enter a label")
    try:
        point(args.label.strip())
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Point failed: {exc}")
