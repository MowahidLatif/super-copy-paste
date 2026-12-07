#!/usr/bin/env bash
# Builds dist/supercopypaste (single binary). Runtime still needs: xclip xdotool (X11)
# or wl-clipboard + ydotool/wtype (Wayland).
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv-build
source .venv-build/bin/activate
pip install -q --upgrade pip
pip install -q ".[dev]"
pyinstaller --noconfirm --clean --onefile --name supercopypaste --collect-submodules supercopypaste --collect-data supercopypaste scripts/entry.py
echo "Built dist/supercopypaste"
