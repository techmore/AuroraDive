"""Find one visible label in a selected KDE region. Never dispatch input."""
import argparse
import csv
import io
from pathlib import Path
import subprocess
import tempfile


def run(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, text=True).stdout


def locate(image, label):
    tsv = run("tesseract", image, "stdout", "-l", "eng", "--psm", "11", "tsv")
    lines = {}
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] == "5" and row["text"]:
            key = tuple(row[k] for k in ("page_num", "block_num", "par_num", "line_num"))
            lines.setdefault(key, []).append(row)
    words = label.casefold().split()
    matches = []
    for line in lines.values():
        for i in range(len(line) - len(words) + 1):
            span = line[i:i + len(words)]
            if [r["text"].casefold() for r in span] != words:
                continue
            if any(float(r["conf"]) < 55 for r in span):
                continue
            matches.append((
                min(int(r["left"]) for r in span), min(int(r["top"]) for r in span),
                max(int(r["left"]) + int(r["width"]) for r in span),
                max(int(r["top"]) + int(r["height"]) for r in span),
            ))
    if len(matches) != 1:
        raise SystemExit(f"Found {len(matches)} confident matches. Select a tighter region or change the label.")
    return matches[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", help='e.g. "Circle Star"')
    parser.add_argument("--image", type=Path, help="use a local PNG instead of Spectacle")
    parser.add_argument("--output", type=Path, help="save a new PNG instead of opening a temporary preview")
    args = parser.parse_args()
    verb, _, label = args.command.strip().partition(" ")
    if verb.casefold() != "circle" or not label.strip():
        parser.error("Only Circle <label> is supported")
    preview(label, args.image, args.output)


def preview(label, image=None, output=None):
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "region.png"
        if image:
            source.write_bytes(image.read_bytes())
        else:
            run("spectacle", "-b", "-n", "-r", "-o", source)
        if not source.is_file():
            raise SystemExit("No region captured")
        x, y, right, bottom = locate(source, label)
        shape = f"roundrectangle {x-9},{y-7} {right+9},{bottom+7} 10,10"
        preview = Path(tmp) / "guide.png"
        run("magick", source, "-fill", "none", "-stroke", "#ed3058",
            "-strokewidth", "4", "-draw", shape, preview)
        if output:
            with output.open("xb") as out:
                out.write(preview.read_bytes())
        else:
            run("gwenview", preview)


if __name__ == "__main__":
    main()
