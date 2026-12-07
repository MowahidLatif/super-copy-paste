#!/usr/bin/env bash
# Builds dist/SuperCopyPaste.app (background agent, no Dock icon) + dist/supercopypaste CLI.
# Unsigned/ad-hoc signed: fine for your own Mac. Developer ID signing + notarization is milestone M3.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv-build
source .venv-build/bin/activate
pip install -q --upgrade pip
pip install -q ".[dev]"
pyinstaller --noconfirm --clean --windowed --name SuperCopyPaste \
  --osx-bundle-identifier com.supercopypaste.app \
  --collect-submodules supercopypaste --collect-data supercopypaste scripts/entry.py
/usr/libexec/PlistBuddy -c "Add :LSUIElement bool true" dist/SuperCopyPaste.app/Contents/Info.plist || true
codesign --force --deep --sign - dist/SuperCopyPaste.app   # stable identity so the Accessibility grant sticks
pyinstaller --noconfirm --onefile --name supercopypaste --collect-submodules supercopypaste --collect-data supercopypaste scripts/entry.py
echo "Built dist/SuperCopyPaste.app and dist/supercopypaste"
echo "Open the .app once, then allow it in System Settings → Privacy & Security → Accessibility."
