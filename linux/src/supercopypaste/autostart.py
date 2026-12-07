"""Start-at-login for each OS (LaunchAgent / HKCU Run key / XDG autostart)."""
from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path

from . import paths

LABEL = "com.supercopypaste.agent"


def _command() -> list[str]:
    if getattr(sys, "frozen", False):  # PyInstaller build
        return [sys.executable, "run", "--background"]
    exe = sys.executable
    if sys.platform == "win32":
        pythonw = Path(exe).with_name("pythonw.exe")  # no console window at login
        if pythonw.exists():
            exe = str(pythonw)
    return [exe, "-m", "supercopypaste", "run", "--background"]


def _mac_plist() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def _linux_desktop() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "autostart" / "supercopypaste.desktop"


def enable() -> str:
    cmd = _command()
    if sys.platform == "darwin":
        import plistlib
        log = str(paths.data_dir() / "daemon.log")
        paths.ensure_private_dir(paths.data_dir())
        plist = {
            "Label": LABEL,
            "ProgramArguments": cmd,
            "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False},
            "StandardOutPath": log,
            "StandardErrorPath": log,
            "ProcessType": "Interactive",
        }
        p = _mac_plist()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(plistlib.dumps(plist))
        subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(p)], capture_output=True)
        return (f"Installed {p}. It starts at login.\n"
                f"Grant Accessibility to this exact binary: {cmd[0]}\n"
                "(System Settings → Privacy & Security → Accessibility → +)")
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                            0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "SuperCopyPaste", 0, winreg.REG_SZ, subprocess.list2cmdline(cmd))
        return "Added SuperCopyPaste to HKCU\\...\\Run. It starts at login."
    p = _linux_desktop()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        "[Desktop Entry]\nType=Application\nName=SuperCopyPaste\n"
        f"Exec={shlex.join(cmd)}\nX-GNOME-Autostart-enabled=true\nNoDisplay=true\n",
        encoding="utf-8",
    )
    return f"Installed {p}. It starts at login."


def disable() -> str:
    if sys.platform == "darwin":
        p = _mac_plist()
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(p)], capture_output=True)
        p.unlink(missing_ok=True)
        return "Removed LaunchAgent."
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                                0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, "SuperCopyPaste")
        except FileNotFoundError:
            pass
        return "Removed Run key."
    _linux_desktop().unlink(missing_ok=True)
    return "Removed autostart entry."


def status() -> str:
    if sys.platform == "darwin":
        return "enabled" if _mac_plist().exists() else "disabled"
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                winreg.QueryValueEx(k, "SuperCopyPaste")
                return "enabled"
        except FileNotFoundError:
            return "disabled"
    return "enabled" if _linux_desktop().exists() else "disabled"
