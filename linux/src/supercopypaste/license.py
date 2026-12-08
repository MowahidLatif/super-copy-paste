"""Trial and license gating (LIC-1, LIC-2).

Local-only implementation: trial start is recorded in the per-OS data directory.
No network calls or Keychain access in v1 — the server and platform secure-storage
integrations are deferred to future iterations.
"""
from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Literal

TRIAL_DAYS = 7


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _machine_id() -> str:
    """Return a stable per-machine identifier (best-effort; falls back to a fixed string)."""
    try:
        if sys.platform == "darwin":
            import subprocess
            r = subprocess.run(
                ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                capture_output=True, text=True, timeout=3,
            )
            for line in r.stdout.splitlines():
                if "IOPlatformUUID" in line:
                    return line.split('"')[-2]
        elif sys.platform == "win32":
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\Microsoft\Cryptography") as k:
                return str(winreg.QueryValueEx(k, "MachineGuid")[0])
        else:
            mid = Path("/etc/machine-id")
            if mid.exists():
                return mid.read_text().strip()
    except Exception:
        pass
    return "unknown-machine"


def _device_id() -> str:
    raw = _machine_id() + "supercopypaste-v1"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


@dataclass
class TrialState:
    first_launch: datetime   # UTC
    is_expired: bool
    days_remaining: int      # 0 when expired; can be negative


@dataclass
class LicenseState:
    key: str | None = None
    activated_at: datetime | None = None
    expires_at: datetime | None = None   # None = lifetime key


class LicenseManager:
    """Manages trial state and license keys locally.

    ``_now_fn`` is injectable for deterministic testing.
    """

    def __init__(self, license_file: Path, _now_fn: Callable[[], datetime] | None = None):
        self._path = license_file
        self._now_fn = _now_fn or _now_utc
        self._data: dict = {}
        self._load()

    # ------------------------------------------------------------------ public

    def device_id(self) -> str:
        return _device_id()

    def status(self) -> Literal["trial_active", "trial_expired", "licensed", "grace"]:
        if self._is_licensed():
            return "licensed"
        trial = self._trial_state()
        if trial.is_expired:
            return "trial_expired"
        return "trial_active"

    def paste_allowed(self) -> bool:
        return self.status() in ("trial_active", "licensed", "grace")

    def trial_state(self) -> TrialState:
        return self._trial_state()

    def activate(self, key: str) -> bool:
        """Record a license key.  Raises ValueError for empty / whitespace input."""
        if not key or not key.strip():
            raise ValueError("license key must not be empty")
        self._data["license_key"] = key.strip()
        self._data["activated_at"] = self._now_fn().isoformat()
        self._save()
        return True

    def deactivate(self) -> None:
        self._data.pop("license_key", None)
        self._data.pop("activated_at", None)
        self._save()

    # ---- test helpers -------------------------------------------------------

    def debug_set_elapsed(self, days: float) -> None:
        """Test-only: backdate first_launch so the trial appears to have elapsed ``days``.

        Raises RuntimeError if called outside a pytest session so it can never
        corrupt the real license file at runtime.
        """
        import os
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            raise RuntimeError("debug_set_elapsed() must only be called from tests")
        backdated = self._now_fn() - timedelta(days=days)
        self._data["trial_start"] = backdated.isoformat()
        self._save()

    # ----------------------------------------------------------------- private

    def _trial_state(self) -> TrialState:
        raw = self._data.get("trial_start")
        if raw is None:
            # First call: record now as trial start.
            first = self._now_fn()
            self._data["trial_start"] = first.isoformat()
            self._save()
        else:
            first = datetime.fromisoformat(raw)
            if first.tzinfo is None:
                first = first.replace(tzinfo=timezone.utc)
        elapsed = (self._now_fn() - first).total_seconds() / 86400
        remaining = int(TRIAL_DAYS - elapsed)
        return TrialState(
            first_launch=first,
            is_expired=elapsed >= TRIAL_DAYS,
            days_remaining=max(remaining, 0),
        )

    def _is_licensed(self) -> bool:
        key = self._data.get("license_key")
        if not key:
            return False
        expires_raw = self._data.get("expires_at")
        if expires_raw:
            expires = datetime.fromisoformat(expires_raw)
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            if self._now_fn() > expires:
                return False
        return True

    def _load(self) -> None:
        try:
            self._data = json.loads(self._path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            self._data = {}

    def _save(self) -> None:
        from . import paths as _paths
        _paths.ensure_private_dir(self._path.parent)
        _paths.write_private_file(self._path, json.dumps(self._data, indent=2).encode("utf-8"))
