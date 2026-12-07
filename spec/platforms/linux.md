# Linux

The Python app in `linux/` (also the interim Windows build and the reference
implementation for every platform).

- **LNX-1** X11: hotkeys via `XGrabKey` on the root window (every CapsLock/NumLock
  variant); ungrab the keyboard immediately on press so the synthesized keystroke reaches
  the app. Clipboard via `xclip`; keys via `xdotool key --clearmodifiers`.
- **LNX-2** X11 clipboard tools can re-offer only one format: after a slot paste a rich
  clipboard comes back as plain text, or as the image if it held only an image. Documented limit.
- **LNX-3** Wayland: apps can't grab global hotkeys or see the focused app. Users bind
  desktop shortcuts to `supercopypaste store N` / `paste N`. Clipboard via
  `wl-clipboard`; keys via `ydotool` (or `wtype` on wlroots/KDE); at least 200 ms before
  sending keys so the shortcut's modifiers are released. Experimental.
- **LNX-4** The window: `pywebview` (WebKitGTK or Qt) rendering `ui/index.html`, in its own
  process, talking to the engine over the local IPC channel.
- **LNX-5** Local IPC: Unix socket in the data folder (`0600`), authenticated with a random
  key in `ipc.key`, JSON messages only.
- **LNX-6** Packaging: AppImage and Flatpak (Flathub can list it for free; payment goes through
  the website license). Runtime needs: `xclip xdotool` (X11) or `wl-clipboard ydotool` (Wayland).
- **LNX-7** Start at login: XDG autostart `.desktop` file running `run --background`.
