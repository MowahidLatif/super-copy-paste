"""Command-line entry point: daemon, console, and slot commands."""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
import time
from datetime import datetime

from . import __version__, ipc, paths
from .config import ConfigError, Config, default_config_text, load_config
from .license import LicenseManager
from .tray import TrayController
from .engine import Engine, Job, SlotCoordinator
from .events import (ConsolePrinter, Event, EventBus, EventRing, JsonlFileLogger, content_hash,
                     format_event, make_preview, _use_color)
from .history import HistoryStore
from .panel_api import PanelAPI, PanelContext
from .presets import PresetStore
from .panel import panel_command, run_window, spawn_detached
from .platform import get_backend
from .platform.base import BackendUnavailable, HotkeyError
from .slots import NUM_SLOTS, SlotStore


def _mods_label(mods: frozenset[str], compact: bool = False) -> str:
    if sys.platform == "darwin":
        sym = {"ctrl": "⌃", "alt": "⌥", "shift": "⇧", "meta": "⌘"}
        return "".join(sym[m] for m in ("ctrl", "alt", "shift", "meta") if m in mods)
    name = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift",
            "meta": "Win" if sys.platform == "win32" else "Super"}
    if compact:
        name = {"ctrl": "Ctrl", "alt": "Alt", "shift": "⇧", "meta": "Win" if sys.platform == "win32" else "Super"}
    return "+".join(name[m] for m in ("ctrl", "alt", "shift", "meta") if m in mods) + "+"


def _slot_summaries(store: SlotStore, show: bool) -> list[dict]:
    out = []
    for i, s in enumerate(store.all()):
        if s is None:
            out.append({"slot": i, "empty": True})
            continue
        d = {"slot": i, "empty": False, "length": len(s.text), "hash": content_hash(s.text),
             "storedAt": datetime.fromtimestamp(s.stored_at).isoformat(timespec="seconds"),
             "sourceApp": s.source_app}
        if show:
            d["preview"] = make_preview(s.text)
        out.append(d)
    return out


def _print_slots(rows: list[dict]) -> None:
    for r in rows:
        if r["empty"]:
            print(f"  [{r['slot']}]  (empty)")
        else:
            extra = f'  "{r["preview"]}"' if "preview" in r else ""
            app = f"  from {r['sourceApp']}" if r.get("sourceApp") else ""
            print(f"  [{r['slot']}]  len={r['length']:<6} hash={r['hash']}  {r['storedAt']}{app}{extra}")


def _load_cfg() -> Config:
    try:
        return load_config()
    except ConfigError as e:
        sys.exit(f"Config error in {paths.config_file()}:\n  {e}")


def _build(cfg: Config, console: bool, backend_name: str | None = None):
    try:
        backend = get_backend(cfg, backend_name)
    except BackendUnavailable as e:
        sys.exit(f"Cannot start: {e}")
    bus = EventBus()
    if cfg.log_to_file:
        bus.subscribe(JsonlFileLogger(max_bytes=cfg.log_max_bytes))
    if console:
        bus.subscribe(ConsolePrinter(show_preview=cfg.show_previews))
    slots = SlotStore(persist=cfg.persist_slots)
    history = HistoryStore(per_slot=cfg.history_per_slot, persist=cfg.history_persist and cfg.persist_slots,
                           enabled=cfg.history_enabled)
    return backend, bus, slots, Engine(cfg, backend, slots, bus, history=history)


# ----------------------------------------------------------------- daemon ---

def cmd_run(args) -> int:
    cfg = _load_cfg()
    if cfg.show_previews:
        print("WARNING: privacy.show_previews=true — clipboard content will appear in logs",
              file=sys.stderr)
    backend, bus, slots, engine = _build(cfg, console=args.console, backend_name=args.backend)
    ring = EventRing()
    bus.subscribe(ring)
    stop = threading.Event()
    # The central save/paste mechanism: hotkeys, CLI and UI all go through it, so only
    # one slot is ever being saved or pasted and every other slot waits (or is refused).
    license_mgr = LicenseManager(paths.license_file())
    coordinator = SlotCoordinator(engine, busy_behavior=cfg.busy_behavior,
                                  wait_timeout_ms=cfg.lock_wait_timeout_ms,
                                  license=license_mgr)

    def _open_panel_fn():
        try:
            spawn_detached(panel_command())
        except OSError as e:
            print(f"  could not open the control window: {e}", file=sys.stderr)

    tray = TrayController(coordinator, slots, stop, _open_panel_fn)
    tray_thread = threading.Thread(target=tray.run, name="scp-tray", daemon=True)
    tray_thread.start()

    def handle(req: dict) -> dict:
        cmd = req.get("cmd")
        if cmd == "ping":
            return {"ok": True, "pid": os.getpid(), "backend": backend.name, "version": __version__,
                    "lock": coordinator.state()}
        if cmd == "panel":
            if panel_api is None:
                return {"error": "the control panel is turned off ([ui] enabled = false)", "code": "disabled"}
            try:
                return panel_api.handle(req.get("method"), req.get("args"))
            except (ValueError, TypeError) as e:
                return {"error": str(e), "code": "bad_request"}
        if cmd in ("store", "paste"):
            slot = int(req["slot"])
            if not 0 <= slot < NUM_SLOTS:
                return {"ok": False, "error": "slot must be 0-9"}
            e = coordinator.run(Job(cmd, slot, "cli"))
            if e is None:
                return {"ok": False, "error": "timed out waiting for the slot lock"}
            return {"ok": e.status == "success", "event": e.to_dict()}
        if cmd == "list":
            return {"ok": True, "slots": _slot_summaries(slots, bool(req.get("show")))}
        if cmd == "clear":
            coordinator.run(Job("clear", req.get("slot"), "cli"))
            return {"ok": True}
        if cmd == "shutdown":
            stop.set()
            return {"ok": True}
        return {"ok": False, "error": f"unknown command {cmd!r}"}

    panel_api = None
    try:
        server = ipc.IPCServer(handle).start()
    except ipc.AlreadyRunning as e:
        print(e, file=sys.stderr)
        return 1

    # Launch defaults ("At launch" in the panel) are put back every start.
    presets = PresetStore()
    engine.apply_presets(presets.all())

    store_lbl, paste_lbl = _mods_label(cfg.store_mods), _mods_label(cfg.paste_mods)
    if cfg.ui_enabled:
        panel_api = PanelAPI(PanelContext(
            coordinator=coordinator, slots=slots, history=engine.history, presets=presets, ring=ring,
            labels={"store": _mods_label(cfg.store_mods, compact=True),
                    "paste": _mods_label(cfg.paste_mods, compact=True)},
            notify=cfg.ui_notify, backend_name=backend.name, store_mode=cfg.store_mode,
            write_clipboard=engine.copy_to_clipboard,
        ))

    def _sig(*_):
        stop.set()

    signal.signal(signal.SIGINT, _sig)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _sig)

    print(f"SuperCopyPaste {__version__}  backend={backend.name}  pid={os.getpid()}")
    for n in backend.notes:
        print(f"  note: {n}")
    print(f"  config: {paths.config_file()}")
    print(f"  log:    {paths.log_file()}  (watch it with `supercopypaste console`)")
    print(f"  slots:  {paths.slots_file()}  (saved on this computer)")
    if panel_api:
        print("  panel:  `supercopypaste panel` opens the control window")
        if cfg.ui_open_on_launch and not args.background:
            try:
                spawn_detached(panel_command())
            except OSError as e:
                print(f"  could not open the control window: {e}", file=sys.stderr)

    def on_ready(warnings: list[str]) -> None:
        mode = "copy selection + store" if cfg.store_mode == "copy_selection" else "store clipboard"
        print(f"  {mode} -> slot N: {store_lbl}N    Paste slot N: {paste_lbl}N    (N = 0-9)")
        print(f"  locking: one slot at a time; others {'wait' if cfg.busy_behavior == 'wait' else 'are refused'}")
        for w in warnings:
            print(f"  WARNING: {w}")
        print("Running. Press Ctrl+C to quit." if sys.stdin and sys.stdin.isatty() else "Running.", flush=True)
        engine.info(f"started (backend={backend.name})")

    def _hotkey_cb(action: str, slot: int, mods: frozenset) -> None:
        if tray.paused.is_set():
            return   # slot hotkeys suspended; OS Ctrl+C/V / ⌘C/V are unaffected
        coordinator(action, slot, mods)

    try:
        if backend.hotkeys and cfg.hotkeys_enabled and not args.no_hotkeys:
            try:
                backend.hotkeys.run({"store": cfg.store_mods, "paste": cfg.paste_mods},
                                    _hotkey_cb, stop, on_ready)
            except HotkeyError as e:
                print(f"\nHotkeys unavailable: {e}", file=sys.stderr)
                engine._error("hotkeys_unavailable", str(e))
                return 2
        else:
            if not backend.hotkeys:
                print("  Global hotkeys are not available on this backend; bind your desktop's")
                print("  keyboard shortcuts to `supercopypaste store N` and `supercopypaste paste N`.")
            print("Running (CLI/IPC only).", flush=True)
            engine.info(f"started without hotkeys (backend={backend.name})")
            while not stop.wait(0.5):
                pass
    finally:
        coordinator.close()
        server.close()
        engine.info("stopped")
    print("Stopped.")
    return 0


def cmd_panel(args) -> int:
    """Open the control window (this process becomes the window). If the engine isn't
    running, the window offers to start it."""
    return run_window()


# ------------------------------------------------------------ slot commands ---

def _store_or_paste(args, cmd: str) -> int:
    slot = args.slot
    try:
        resp = ipc.request(cmd, slot=slot)
        e = Event.from_dict(resp["event"]) if "event" in resp else None
        if e:
            print(format_event(e, _use_color(sys.stdout)))
        else:
            print(resp.get("error"), file=sys.stderr)
        return 0 if resp.get("ok") else 1
    except ipc.DaemonNotRunning:
        pass
    # No daemon: do it in-process (also what Wayland shortcut bindings rely on).
    cfg = _load_cfg()
    _, _, _, engine = _build(cfg, console=True, backend_name=args.backend)
    e = engine.store(slot, trigger="cli") if cmd == "store" else engine.paste(slot, trigger="cli")
    return 0 if e.status == "success" else 1


def cmd_store(args) -> int:
    return _store_or_paste(args, "store")


def cmd_paste(args) -> int:
    return _store_or_paste(args, "paste")


def cmd_list(args) -> int:
    try:
        rows = ipc.request("list", show=args.show)["slots"]
    except ipc.DaemonNotRunning:
        cfg = _load_cfg()
        rows = _slot_summaries(SlotStore(persist=cfg.persist_slots), args.show)
    _print_slots(rows)
    return 0


def cmd_clear(args) -> int:
    try:
        ipc.request("clear", slot=args.slot)
    except ipc.DaemonNotRunning:
        SlotStore().clear(args.slot)
    print("Cleared " + ("all slots." if args.slot is None else f"slot {args.slot}."))
    return 0


def cmd_status(args) -> int:
    try:
        r = ipc.request("ping")
        print(f"running  pid={r['pid']}  backend={r['backend']}  version={r['version']}")
        lock = r.get("lock") or {}
        if lock.get("active"):
            a = lock["active"]
            print(f"  busy: {a['action']} slot {a['slot']} (other slots locked)")

        return 0
    except ipc.DaemonNotRunning:
        print("not running")
        return 1


def cmd_stop(args) -> int:
    try:
        ipc.request("shutdown")
        print("stopping")
        return 0
    except ipc.DaemonNotRunning:
        print("not running")
        return 1


# ----------------------------------------------------------------- console ---

def cmd_console(args) -> int:
    """Live, filterable view of events.jsonl. Works in any terminal window."""
    path = paths.log_file()
    color = _use_color(sys.stdout)
    cfg = _load_cfg()
    show_preview = cfg.show_previews and not args.redact

    def wanted(e: Event) -> bool:
        if args.slot is not None and e.slotIndex != args.slot:
            return False
        if args.type and e.eventType.lower() != args.type.lower():
            return False
        if args.app and args.app.lower() not in ((e.sourceApp or "") + (e.targetApp or "")).lower():
            return False
        return True

    def emit(line: str) -> None:
        try:
            e = Event.from_dict(json.loads(line))
        except (ValueError, TypeError):
            return
        if wanted(e):
            print(format_event(e, color, show_preview), flush=True)

    print(f"SuperCopyPaste console  ({path})  previews={'on' if show_preview else 'off'}  Ctrl+C to quit")
    pos, inode = 0, None
    if path.exists():
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for line in lines[-args.lines:]:
            emit(line)
        pos, inode = path.stat().st_size, path.stat().st_ino
    if args.no_follow:
        return 0
    try:
        while True:
            time.sleep(0.2)
            if not path.exists():
                continue
            st = path.stat()
            if st.st_ino != inode or st.st_size < pos:  # rotated
                pos, inode = 0, st.st_ino
            if st.st_size > pos:
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    fh.seek(pos)
                    chunk = fh.read()
                    pos = fh.tell()
                for line in chunk.splitlines():
                    emit(line)
    except KeyboardInterrupt:
        return 0


# ----------------------------------------------------------------- misc ---

def cmd_config(args) -> int:
    path = paths.config_file()
    if args.reset:
        paths.ensure_private_dir(path.parent)
        if path.exists():
            path.replace(path.with_suffix(".toml.bak"))
        path.write_text(default_config_text(), encoding="utf-8")
        print(f"Wrote default config to {path} (old one saved as config.toml.bak)")
        return 0
    if args.path:
        print(path)
        return 0
    if not path.exists():
        load_config()  # creates it
    print(path.read_text(encoding="utf-8"))
    return 0


def cmd_doctor(args) -> int:
    print(f"SuperCopyPaste {__version__}  python {sys.version.split()[0]}  platform {sys.platform}")
    print(f"  config: {paths.config_file()}")
    print(f"  data:   {paths.data_dir()}")
    ok = True
    try:
        cfg = load_config()
        print(f"  config OK: store={_mods_label(cfg.store_mods)}N  paste={_mods_label(cfg.paste_mods)}N")
    except ConfigError as e:
        print(f"  CONFIG ERROR: {e}")
        return 1
    try:
        backend = get_backend(cfg, args.backend)
        print(f"  backend: {backend.name}")
        for n in backend.notes:
            print(f"    note: {n}")
        check = getattr(backend, "check_permissions", None)
        if check:
            for problem in check():
                ok = False
                print(f"    PROBLEM: {problem}")
        try:
            text = backend.clipboard.read_text()
            print(f"    clipboard read OK ({'empty/non-text' if text is None else f'{len(text)} chars of text'})")
        except Exception as e:
            ok = False
            print(f"    PROBLEM: clipboard read failed: {e}")
    except BackendUnavailable as e:
        ok = False
        print(f"  PROBLEM: {e}")
    print(f"  daemon: {'running' if ipc.daemon_running() else 'not running'}")
    print("All good." if ok else "Fix the problems above, then run `supercopypaste run --console`.")
    return 0 if ok else 1


def cmd_autostart(args) -> int:
    from . import autostart
    if args.action == "enable":
        print(autostart.enable())
    elif args.action == "disable":
        print(autostart.disable())
    else:
        print(autostart.status())
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="supercopypaste", description="10 numbered clipboard slots with global hotkeys.")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--backend", help="force a backend: macos | windows | x11 | wayland | fake")
    sub = p.add_subparsers(dest="command")

    r = sub.add_parser("run", help="start the background engine (foreground process)")
    r.add_argument("--console", action="store_true", help="also print live events to this terminal")
    r.add_argument("--no-hotkeys", action="store_true", help="don't register global hotkeys (CLI/IPC only)")
    r.add_argument("--background", action="store_true", help="don't open the control window (used at login)")
    r.set_defaults(fn=cmd_run)

    u = sub.add_parser("panel", aliases=["ui"], help="open the control window (slots, history, assign)")
    u.set_defaults(fn=cmd_panel)

    for name, fn, help_ in (("store", cmd_store, "store the current clipboard into slot N"),
                            ("paste", cmd_paste, "paste slot N into the focused app")):
        s = sub.add_parser(name, help=help_)
        s.add_argument("slot", type=int, choices=range(NUM_SLOTS), metavar="N")
        s.set_defaults(fn=fn)

    ls = sub.add_parser("list", help="show slot metadata")
    ls.add_argument("--show", action="store_true", help="include content previews")
    ls.set_defaults(fn=cmd_list)

    c = sub.add_parser("clear", help="clear slot N, or all slots")
    c.add_argument("slot", type=int, nargs="?", choices=range(NUM_SLOTS), metavar="N")
    c.set_defaults(fn=cmd_clear)

    con = sub.add_parser("console", help="live event console (tails the event log)")
    con.add_argument("--slot", type=int, choices=range(NUM_SLOTS), metavar="N")
    con.add_argument("--type", choices=["store", "paste", "error", "info"])
    con.add_argument("--app", help="substring match on app name / bundle id")
    con.add_argument("--lines", type=int, default=20, help="history lines to show first")
    con.add_argument("--redact", action="store_true", help="hide previews even if enabled in config")
    con.add_argument("--no-follow", action="store_true", help="print history and exit")
    con.set_defaults(fn=cmd_console)

    sub.add_parser("status", help="is the daemon running?").set_defaults(fn=cmd_status)
    sub.add_parser("stop", help="stop the running daemon").set_defaults(fn=cmd_stop)
    sub.add_parser("doctor", help="check dependencies, permissions and config").set_defaults(fn=cmd_doctor)

    cf = sub.add_parser("config", help="print the config file")
    cf.add_argument("--path", action="store_true", help="print only the path")
    cf.add_argument("--reset", action="store_true", help="rewrite the default config")
    cf.set_defaults(fn=cmd_config)

    a = sub.add_parser("autostart", help="start at login")
    a.add_argument("action", choices=["enable", "disable", "status"])
    a.set_defaults(fn=cmd_autostart)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    argv = sys.argv[1:] if argv is None else argv
    if not argv and getattr(sys, "frozen", False):
        argv = ["run"]  # double-clicked .app / .exe: just start the engine
    args = parser.parse_args(argv)
    if not getattr(args, "fn", None):
        parser.print_help()
        return 0
    return args.fn(args) or 0


if __name__ == "__main__":
    sys.exit(main())
