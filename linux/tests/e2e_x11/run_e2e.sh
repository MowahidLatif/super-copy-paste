#!/usr/bin/env bash
# End-to-end on a virtual X11 display: real global hotkeys, real clipboard, real paste.
# Needs: Xvfb openbox xclip xdotool python3-tk, and `pip install python-xlib`.
#   sudo apt install xvfb openbox xclip xdotool python3-tk
# TK_PYTHON=/usr/bin/python3.12 if your default python3 has no tkinter.
# Expected: target text "alphabeta ✓ORIGINAL CLIPBOARDpicked from selection" + newline + "alphabeta ✓",
#           clipboard "ORIGINAL CLIPBOARD".
set -u
export DISPLAY=:99
pgrep -x Xvfb >/dev/null || (Xvfb :99 -screen 0 1280x800x24 >/dev/null 2>&1 &)
sleep 0.5
export SUPERCOPYPASTE_HOME=/tmp/scp-e2e
export NO_COLOR=1
rm -rf "$SUPERCOPYPASTE_HOME" /tmp/target.txt
SRC="$(cd "$(dirname "$0")/../../src" && pwd)"

pgrep -x openbox >/dev/null || (openbox >/dev/null 2>&1 &)
sleep 0.5
${TK_PYTHON:-python3} "$(dirname "$0")/target_app.py" /tmp/target.txt &
TARGET=$!
sleep 1.5

PYTHONPATH=$SRC python3 -m supercopypaste run --console --background > /tmp/daemon.log 2>&1 &
DAEMON=$!
sleep 1.5

copy() { printf '%s' "$1" | xclip -selection clipboard -i >/dev/null 2>&1; sleep 0.2; }

# 1) Copy-and-store: select text in the app and press the store hotkey (no Ctrl+C first)
copy "CLIPBOARD BEFORE"
xdotool type --delay 15 "picked from selection"; sleep 0.3
xdotool key ctrl+slash; sleep 0.2          # Tk: select all
xdotool key ctrl+alt+3; sleep 0.8
echo "== clipboard after copy-and-store (must still be CLIPBOARD BEFORE): $(xclip -selection clipboard -o)"
xdotool key Delete; sleep 0.3              # empty the text box again

# 2) Classic flow: copy first, then store (nothing selected -> stores the clipboard)
copy "alpha";  xdotool key ctrl+alt+1; sleep 0.8
copy "beta ✓"; xdotool key ctrl+alt+2; sleep 0.8
copy "ORIGINAL CLIPBOARD"
xdotool key ctrl+alt+shift+1; sleep 0.8
xdotool key ctrl+alt+shift+2; sleep 0.8
xdotool key ctrl+alt+shift+7; sleep 0.5   # empty slot
xdotool key ctrl+v; sleep 0.5             # normal paste must give the ORIGINAL clipboard
xdotool key ctrl+alt+shift+3; sleep 0.8   # the slot filled from the selection

# 3) Central lock: two paste hotkeys back-to-back. The second waits for the first,
#    then runs; nothing interleaves.
xdotool key ctrl+alt+shift+1 ctrl+alt+shift+2; sleep 1.5

echo "== target app text:";      cat /tmp/target.txt; echo
echo "== clipboard after:";      xclip -selection clipboard -o; echo
echo "== slots:";                PYTHONPATH=$SRC python3 -m supercopypaste list
echo "== persistence (restart):"
PYTHONPATH=$SRC python3 -m supercopypaste stop; sleep 1
PYTHONPATH=$SRC python3 -m supercopypaste list
echo "== daemon console:";       cat /tmp/daemon.log
kill $TARGET 2>/dev/null; kill $DAEMON 2>/dev/null
