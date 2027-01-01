#!/usr/bin/env bash
# Explicit allowlist excludes test_mic.py, which needs a live PipeWire session.
set -euo pipefail
cd "$(dirname "$0")/.."
exec nix shell --impure --expr '
  with (builtins.getFlake "nixpkgs").legacyPackages.${builtins.currentSystem};
  [ (python3.withPackages (p: [p.pyqt6 p.dbus-python])) imagemagick tesseract fontconfig ]
' --command bash -eu -c '
  unset DISPLAY WAYLAND_DISPLAY XDG_RUNTIME_DIR
  export DBUS_SESSION_BUS_ADDRESS=disabled: QT_QPA_PLATFORM=offscreen
  export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/linux:$PWD/tests"
  python3 -m unittest test_cleanup test_recognize test_voice test_paste point_test test_speech test_inline test_live test_macinspect
  bash linux/test.sh
  echo "Synthetic OCR tests passed."
'
