#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for words in "Star" "Star Star" "Save As"; do
  magick -size 480x150 xc:white -font "$(fc-match -f '%{file}' sans)" -pointsize 48 -gravity center -annotate 0 "$words" "$tmp/$words.png"
done
python3 guide.py 'Circle star' --image "$tmp/Star.png" --output "$tmp/out.png"
magick "$tmp/out.png" -format %c histogram:info: | grep -iq "#ED3058"
python3 guide.py 'Circle Save As' --image "$tmp/Save As.png" --output "$tmp/phrase.png"
for words in "Star Star" "Save As"; do
  if python3 guide.py 'Circle Star' --image "$tmp/$words.png" --output "$tmp/fail.png"; then exit 1; fi
done
test ! -e "$tmp/fail.png"
