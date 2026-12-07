"""Start a real daemon process (fake backend) and drive it through the CLI over IPC."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

SRC = str(Path(__file__).resolve().parents[1] / "src")


def cli(*args, env):
    return subprocess.run([sys.executable, "-m", "supercopypaste", *args], env=env,
                          capture_output=True, text=True, timeout=20)


@pytest.fixture
def daemon(isolated_home):
    env = {**os.environ, "PYTHONPATH": SRC, "SUPERCOPYPASTE_BACKEND": "fake",
           "SUPERCOPYPASTE_HOME": str(isolated_home), "NO_COLOR": "1"}
    proc = subprocess.Popen([sys.executable, "-m", "supercopypaste", "run", "--console", "--background"], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for _ in range(100):
        if cli("status", env=env).returncode == 0:
            break
        time.sleep(0.1)
    else:
        proc.kill()
        pytest.fail("daemon did not start: " + proc.stdout.read())
    yield env, proc
    if proc.poll() is None:
        proc.kill()


def test_daemon_roundtrip(daemon):
    env, proc = daemon
    assert "backend=fake" in cli("status", env=env).stdout

    # fake clipboard is empty -> store reports the error, exit code 1
    r = cli("store", "3", env=env)
    assert r.returncode == 1 and "clipboard_empty" in r.stdout

    r = cli("paste", "3", env=env)
    assert r.returncode == 1 and "slot_empty" in r.stdout

    assert "(empty)" in cli("list", env=env).stdout

    # the control window talks to the daemon over the same private channel
    sys.path.insert(0, SRC)
    os.environ["SUPERCOPYPASTE_HOME"] = env["SUPERCOPYPASTE_HOME"]
    from supercopypaste.panel import Bridge
    br = Bridge()
    assert br.call("assign", {"slot": 6, "text": "from the window", "preset": True})["ok"]
    st = br.call("state", {"since": 0})
    assert st["slots"][6]["text"] == "from the window" and st["slots"][6]["preset"]
    assert br.call("assign", {"slot": 99, "text": "x"})["code"] == "bad_request"
    assert "from the window" not in cli("list", env=env).stdout  # list shows metadata only
    assert "[6]  len=15" in cli("list", env=env).stdout
    assert cli("clear", env=env).returncode == 0

    # second instance must refuse to start
    second = cli("run", env=env)
    assert second.returncode == 1 and "already running" in (second.stdout + second.stderr)

    assert cli("stop", env=env).returncode == 0
    proc.wait(timeout=10)
    out = proc.stdout.read()
    assert "Stopped." in out

    # console replays the log
    hist = cli("console", "--no-follow", env=env).stdout
    assert "slot_empty" in hist and "clipboard_empty" in hist
    only = cli("console", "--no-follow", "--type", "error", "--slot", "3", env=env).stdout
    assert "INFO" not in only


def test_doctor_and_config(isolated_home):
    env = {**os.environ, "PYTHONPATH": SRC, "SUPERCOPYPASTE_BACKEND": "fake",
           "SUPERCOPYPASTE_HOME": str(isolated_home)}
    r = cli("--backend", "fake", "doctor", env=env)
    assert r.returncode == 0, r.stdout
    assert "[hotkeys]" in cli("config", env=env).stdout
