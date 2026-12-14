"""Core engine: store / paste orchestration (snapshot -> swap -> paste -> restore)."""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from . import events as ev
from .config import Config
from .events import Event, EventBus
from .history import HistoryStore
from .platform.base import Backend, InjectionError
from .slots import SlotStore

# TYPE_CHECKING guard keeps the import from creating a circular dependency at runtime.
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from .license import LicenseManager


def _safe(fn: Callable, default=None):
    try:
        return fn()
    except Exception:
        return default


# Some apps (e.g. macOS apps using lazy clipboard population) signal ownership before
# the data is fully written.  A short settle wait after detecting the clipboard change
# avoids reading incomplete content.  Can be tuned with per-app config in the future.
_COPY_SETTLE_S: float = 0.02   # was 0.03 (30 ms) hardcoded


class Engine:
    def __init__(self, cfg: Config, backend: Backend, slots: SlotStore, bus: EventBus,
                 sleep: Callable[[float], None] = time.sleep, history: HistoryStore | None = None):
        self.cfg = cfg
        self.backend = backend
        self.slots = slots
        self.bus = bus
        self.history = history or HistoryStore(persist=False, enabled=False)
        self._sleep = sleep
        self._lock = threading.Lock()  # one store/paste at a time, never interleaved
        self._side_events: list[Event] = []  # side-effect events queued inside lock, flushed after

    # ------------------------------------------------------------------ store
    def store(self, slot: int, trigger: str = "hotkey", held_mods: frozenset = frozenset()) -> Event:
        """Save into a slot. In copy_selection mode (hotkey only) we first copy the
        current selection ourselves and put the user's clipboard back afterwards;
        if nothing gets copied we fall back to what was already on the clipboard."""
        with self._lock:
            app = _safe(self.backend.appinfo.frontmost)
            base = dict(slotIndex=slot, sourceApp=app, trigger=trigger)
            settings = self.cfg.store_for_app(app)
            # From the CLI the focused window is the terminal itself, so never copy there.
            if settings.mode == "copy_selection" and trigger == "hotkey":
                result = self._store_selection(slot, base, settings, held_mods)
            else:
                result = self._store_from_clipboard(slot, base, captured="clipboard")
        # Emit side-effect events first, then main result — both outside the lock.
        self._flush_side()
        return self.bus.emit(result)

    def _store_from_clipboard(self, slot: int, base: dict, captured: str) -> Event:
        try:
            text = self.backend.clipboard.read_text()
        except Exception as e:
            return self._mk_error(ev.E_CLIPBOARD_UNAVAILABLE, str(e), **base)
        return self._save(slot, text, base, captured)

    def _store_selection(self, slot: int, base: dict, settings, held_mods: frozenset) -> Event:
        clip = self.backend.clipboard
        try:
            snap = clip.snapshot()
            token = clip.current_token()
        except Exception as e:
            self._side_events.append(Event(ev.INFO,
                message=f"store: snapshot failed, fell back to clipboard: {e!r}", **base))
            return self._store_from_clipboard(slot, base, captured="clipboard")

        pre = self.backend.min_pre_paste_delay_ms
        if pre:
            self._sleep(pre / 1000)
        try:
            self.backend.injector.send(settings.copy_keys, held_mods)
        except Exception as e:
            self._side_events.append(Event(ev.INFO,
                message=f"store: copy key inject failed, fell back to clipboard: {e!r}", **base))
            return self._store_from_clipboard(slot, base, captured="clipboard")

        # Wait for the app to put the selection on the clipboard.
        step = 0.02
        copied = False
        for _ in range(max(1, int(settings.copy_timeout_ms / 1000 / step))):
            self._sleep(step)
            if _safe(lambda: clip.changed_since(token), False):
                copied = True
                break
        if not copied:
            self._side_events.append(Event(ev.INFO,
                message=f"store: clipboard unchanged after {settings.copy_timeout_ms}ms; fell back to clipboard",
                **base))
            return self._store_from_clipboard(slot, base, captured="clipboard")

        self._sleep(_COPY_SETTLE_S)  # some apps write the clipboard in several steps
        try:
            text = clip.read_text()
        except Exception as e:
            text, err = None, e
        else:
            err = None
        # Put the user's own clipboard back: storing must not change what ⌘V/Ctrl+V pastes.
        try:
            clip.restore(snap)
        except Exception as e:
            self._side_events.append(self._mk_error(ev.E_RESTORE_FAILED, str(e), **base))
        if err is not None:
            return self._mk_error(ev.E_CLIPBOARD_UNAVAILABLE, str(err), **base)
        if not text:
            # The app "copied" something without text (an image, an empty web-view selection,
            # app-private data). v1 slots are text-only, so behave like "nothing selected".
            return self._store_from_clipboard(slot, base, captured="clipboard")
        return self._save(slot, text, base, captured="selection")

    def _save(self, slot: int, text: str | None, base: dict, captured: str) -> Event:
        if text is None or text == "":
            has_any = _safe(self.backend.clipboard.has_content, False)
            code = ev.E_CLIPBOARD_NOT_TEXT if (text is None and has_any) else ev.E_CLIPBOARD_EMPTY
            detail = "only text is supported in v1" if code == ev.E_CLIPBOARD_NOT_TEXT else None
            return self._mk_error(code, detail, **base)
        return self._commit(slot, text, captured, base)

    def _commit(self, slot: int, text: str, origin: str, base: dict) -> Event:
        self.slots.set(slot, text, source_app=base.get("sourceApp"), origin=origin)
        self.history.add(slot, text, origin=origin, source_app=base.get("sourceApp"))
        # Return unemitted — caller (store/assign) emits outside the Engine lock.
        return Event(ev.STORE, captured=origin, **base).attach_content(text, self.cfg.show_previews)

    # ------------------------------------------------- assign / clear (UI, CLI)
    def assign(self, slot: int, text: str, trigger: str = "ui", origin: str = "assigned") -> Event:
        """Put a value into a slot directly (typed in the UI, restored from history,
        or a launch default). Overwrites like any store."""
        with self._lock:
            base = dict(slotIndex=slot, trigger=trigger)
            if not text:
                result = self._mk_error(ev.E_CLIPBOARD_EMPTY, "nothing to assign", **base)
            else:
                result = self._commit(slot, text, origin, base)
        self._flush_side()
        return self.bus.emit(result)

    def clear(self, slot: int | None, trigger: str = "ui") -> Event:
        with self._lock:
            self.slots.clear(slot)
            what = "all slots" if slot is None else f"slot {slot}"
            result = Event(ev.INFO, slotIndex=slot, trigger=trigger, message=f"cleared {what}")
        self._flush_side()
        return self.bus.emit(result)

    def copy_to_clipboard(self, text: str) -> None:
        """The panel's Copy button. Holds the engine lock so it can't land in the middle
        of a paste's swap/restore."""
        with self._lock:
            self.backend.clipboard.write_text(text)

    def apply_presets(self, presets: dict[int, str]) -> None:
        for slot, text in sorted(presets.items()):
            self.assign(slot, text, trigger="launch", origin="preset")

    # ------------------------------------------------------------------ paste
    def paste(self, slot: int, trigger: str = "hotkey", held_mods: frozenset = frozenset()) -> Event:
        with self._lock:
            t0 = time.perf_counter()
            stored = self.slots.get(slot)
            app = _safe(self.backend.appinfo.frontmost)
            base = dict(slotIndex=slot, targetApp=app, trigger=trigger)
            if stored is None:
                result = self._mk_error(ev.E_SLOT_EMPTY, None, **base)
            elif self.cfg.block_secure_input and _safe(self.backend.appinfo.secure_input_active, False):
                result = self._mk_error(ev.E_SECURE_INPUT, "a password field has Secure Input enabled", **base)
            else:
                result = self._paste_core(slot, trigger, held_mods, t0, stored, app, base)
        # Emit side-effect events first, then main result — both outside the lock.
        self._flush_side()
        return self.bus.emit(result)

    def _paste_core(self, slot, trigger, held_mods, t0, stored, app, base) -> Event:
        settings = self.cfg.for_app(app)
        clip = self.backend.clipboard

        # 1. snapshot the user's clipboard. If we can't, we must not touch it.
        try:
            snap = clip.snapshot()
        except Exception as e:
            return self._mk_error(ev.E_CLIPBOARD_UNAVAILABLE, f"snapshot failed: {e}", **base)

        # 2. swap in the slot content
        try:
            token = clip.write_text(stored.text)
        except Exception as e:
            self._restore(snap, None, base)
            return self._mk_error(ev.E_CLIPBOARD_UNAVAILABLE, f"write failed: {e}", **base)

        # 3–4. inject and restore — finally guarantees restore even on unexpected exceptions
        try:
            pre = max(settings.pre_paste_delay_ms, self.backend.min_pre_paste_delay_ms)
            if pre:
                self._sleep(pre / 1000)
            try:
                self.backend.injector.send(settings.paste_keys, held_mods)
            except Exception as e:  # InjectionError or anything unexpected
                code = ev.E_PERMISSION if "permission" in str(e).lower() else ev.E_PASTE_FAILED
                return self._mk_error(code, str(e) if isinstance(e, InjectionError) else repr(e), **base)
            latency_ms = (time.perf_counter() - t0) * 1000
            self._sleep(settings.restore_delay_ms / 1000)
            return Event(ev.PASTE, durationMs=latency_ms, **base).attach_content(stored.text, self.cfg.show_previews)
        finally:
            self._restore(snap, token, base)

    def _restore(self, snap, token, base: dict) -> None:
        clip = self.backend.clipboard
        try:
            changed = token is not None and clip.changed_since(token)
        except Exception:
            changed = False  # can't tell; assume unchanged, restore conservatively
        if changed:
            self._side_events.append(
                self._mk_error(ev.E_RESTORE_SKIPPED, "clipboard changed during paste; left it alone", **base))
            return
        try:
            clip.restore(snap)
        except Exception as e:
            self._side_events.append(self._mk_error(ev.E_RESTORE_FAILED, str(e), **base))

    def _flush_side(self) -> None:
        """Emit queued side-effect events outside Engine._lock (called after lock release)."""
        for e in self._side_events:
            self.bus.emit(e)
        self._side_events.clear()

    def _mk_error(self, code: str, detail: str | None = None, **fields) -> Event:
        """Build an error Event without emitting (use inside _lock; caller emits after)."""
        return Event(ev.ERROR, status="fail", errorCode=code, errorDetail=detail, **fields)

    def _error(self, code: str, detail: str | None = None, **fields) -> Event:
        """Build and immediately emit an error Event (for calls outside _lock, e.g. SlotCoordinator)."""
        return self.bus.emit(self._mk_error(code, detail, **fields))

    def info(self, message: str) -> Event:
        return self.bus.emit(Event(ev.INFO, message=message))


@dataclass
class Job:
    action: str                 # store | paste | assign | clear
    slot: int | None
    trigger: str = "hotkey"
    held_mods: frozenset = frozenset()
    text: str | None = None     # for assign
    origin: str = "assigned"    # for assign
    queued_at: float = field(default_factory=time.monotonic)
    started_at: float | None = None
    done: threading.Event = field(default_factory=threading.Event)
    result: Event | None = None

    def describe(self) -> dict:
        return {"action": self.action, "slot": self.slot, "trigger": self.trigger,
                "since": self.started_at}


_VERB = {"store": "saving to", "paste": "pasting", "assign": "assigning", "clear": "clearing"}


class SlotCoordinator:
    """The central save/paste mechanism.

    Exactly one slot operation runs at a time. While it runs, every other slot is
    locked. What happens to a request made meanwhile depends on ``busy_behavior``:

    * ``"wait"`` (default): it is paused and runs, in order, as soon as the current
      operation finishes. If it waited longer than ``wait_timeout_ms`` it is dropped.
    * ``"reject"``: it is refused immediately with ERROR ``slot_locked``.

    Hotkeys call it asynchronously (the OS callback must return instantly); the CLI and
    the UI call ``run()`` and wait for the result.
    """

    def __init__(self, engine: Engine, busy_behavior: str = "wait", wait_timeout_ms: int = 3000,
                 max_pending: int = 5, license: "LicenseManager | None" = None):
        self.engine = engine
        self.busy_behavior = busy_behavior
        self.wait_timeout = wait_timeout_ms / 1000
        self.max_pending = max_pending
        self._license = license
        self._cv = threading.Condition()
        self._pending: deque[Job] = deque()
        self._active: Job | None = None
        self._closed = False
        self._thread = threading.Thread(target=self._worker, name="scp-coordinator", daemon=True)
        self._thread.start()

    # hotkey listeners call coordinator(action, slot, mods)
    def __call__(self, action: str, slot: int, mods: frozenset) -> None:
        self.submit(Job(action, slot, "hotkey", mods))

    def run(self, job: Job, timeout: float = 15.0) -> Event | None:
        self.submit(job)
        job.done.wait(timeout)
        return job.result

    def submit(self, job: Job) -> Job:
        notice = None
        with self._cv:
            blocker = self._active or (self._pending[-1] if self._pending else None)
            if blocker is not None:
                reason = f"slot {blocker.slot} is busy ({_VERB.get(blocker.action, blocker.action)})"
                if self.busy_behavior == "reject":
                    notice = ("reject", reason)
                elif len(self._pending) >= self.max_pending:
                    notice = ("reject", "too many requests waiting")
                else:
                    notice = ("wait", reason)
            if notice is None or notice[0] == "wait":
                self._pending.append(job)
                self._cv.notify_all()
        # emit outside the lock (subscribers may be slow)
        if notice and notice[0] == "reject":
            job.result = self.engine._error(ev.E_SLOT_LOCKED, notice[1], slotIndex=job.slot, trigger=job.trigger)
            job.done.set()
        elif notice:
            self.engine.info(f"slot {job.slot} {job.action} paused: {notice[1]}")
        return job

    def state(self) -> dict:
        with self._cv:
            return {
                "active": self._active.describe() if self._active else None,
                "pending": [j.describe() for j in self._pending],
                "busyBehavior": self.busy_behavior,
            }

    def _worker(self) -> None:
        while True:
            with self._cv:
                while not self._pending and not self._closed:
                    self._cv.wait(1.0)  # wake periodically so expired jobs don't linger
                if self._closed and not self._pending:
                    return
                job = self._pending.popleft()
                expired = time.monotonic() - job.queued_at > self.wait_timeout
                if not expired:
                    job.started_at = time.time()
                    self._active = job
            if expired:
                job.result = self.engine._error(ev.E_SLOT_LOCKED, "waited too long for another slot; dropped",
                                                slotIndex=job.slot, trigger=job.trigger)
                job.done.set()
                continue
            try:
                job.result = self._execute(job)
            except Exception as e:
                job.result = self.engine._error("internal_error", repr(e), slotIndex=job.slot)
            finally:
                with self._cv:
                    self._active = None
                    self._cv.notify_all()
                job.done.set()

    def _execute(self, job: Job) -> Event:
        e = self.engine
        if job.action == "paste" and self._license and not self._license.paste_allowed():
            return e._error(ev.E_LICENSE_REQUIRED,
                            "Trial ended — upgrade to continue pasting",
                            slotIndex=job.slot, trigger=job.trigger)
        if job.action == "store":
            return e.store(job.slot, trigger=job.trigger, held_mods=job.held_mods)
        if job.action == "paste":
            return e.paste(job.slot, trigger=job.trigger, held_mods=job.held_mods)
        if job.action == "assign":
            return e.assign(job.slot, job.text or "", trigger=job.trigger, origin=job.origin)
        if job.action == "clear":
            return e.clear(job.slot, trigger=job.trigger)
        raise ValueError(f"unknown action {job.action}")

    def close(self) -> None:
        with self._cv:
            self._closed = True
            self._cv.notify_all()


# Backwards-compatible name
HotkeyDispatcher = SlotCoordinator
