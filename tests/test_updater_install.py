# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Disposable host replacement exercises the actual staged Python service.

A systemd adapter runs it as a child with loopback and Unix sockets. No system
paths, host service manager, package registry or real Docker are involved.
"""
import json
import os
from pathlib import Path
import shutil
import socket
import stat
import subprocess
import sys
import tempfile

import pytest

from deployment import install_updater as installer
from test_phase8_updater import REPO, fixture
from workout_updater.engine import Engine


class Systemd:
    """Exercise both real listeners without root privileges or host operations."""
    process = None
    fault = None
    enabled = False

    def __init__(self, root):
        self.root = root
        self.calls = []

    def stop(self):
        if self.process:
            self.process.terminate()
            self.process.wait(timeout=5)
            self.process = None

    def __call__(self, action, *args, check=True):
        self.calls.append(action)
        running = self.process is not None and self.process.poll() is None
        result = subprocess.CompletedProcess(args, 0, "")
        if action == "is-active":
            result.stdout = "active" if running else "inactive"
            if check:
                assert running
        elif action == "is-enabled":
            result.returncode = 0 if self.enabled else 1
        elif action == "stop":
            self.stop()
        elif action == "disable":
            self.enabled = False
        elif action == "show":
            result.stdout = str(self.process.pid)
        elif action in ("start", "enable"):
            assert not running
            if action == "enable":
                self.enabled = True
                if self.fault == "start":
                    raise subprocess.CalledProcessError(1, "enable")
            state = self.root / "updater"
            bundle = state / "current" if (state / "current").is_symlink() else state
            runtime = bundle / "runtime"
            self.process = subprocess.Popen(
                [bundle / "venv/bin/python", "-m", "workout_updater", "serve", "--root", self.root],
                cwd=runtime, env=dict(os.environ, PYTHONPATH=str(runtime)),
            )
            if action == "enable" and self.fault == "interrupted":
                raise InterruptedError("Cancelled during startup")
        else:
            assert action == "daemon-reload"
        return result


def existing_python(bundle, deployment):
    """Use the project's test venv, avoiding package downloads inside tests."""
    (bundle / "venv").symlink_to(Path(sys.executable).parent.parent)
    return Path(sys.executable)


@pytest.fixture
def host(monkeypatch):
    # Short paths are necessary for AF_UNIX. The root and the mock unit always
    # reside inside this disposable tree, including if pytest runs as root.
    with tempfile.TemporaryDirectory(dir="/tmp") as directory:
        root, env = fixture(Path(directory))
        for key in ("PATH", "FIXTURE", "APP_SOURCE", "APP_PYTHON"):
            monkeypatch.setenv(key, env[key])
        monkeypatch.setenv("DOCKER_CONFIG", directory)
        adapter = Path(directory) / "bin/docker"
        user = f"{os.getuid() or 10001}:{os.getgid() or 10001}"
        adapter.write_text(adapter.read_text().replace("10001:10001", user))
        shutil.copytree(REPO / "workout_updater", root / "app/workout_updater")
        shutil.copytree(REPO / "deployment", root / "app/deployment")
        monkeypatch.setattr(installer, "UNIT", root / installer.UNIT.name)
        monkeypatch.setattr(installer, "dependencies", existing_python)
        manager = Systemd(root)
        monkeypatch.setattr(installer, "systemctl", manager)
        monkeypatch.setattr(os, "fchown", lambda *args: None)
        monkeypatch.setattr(os, "chown", lambda *args, **kwargs: None)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        try:
            yield manager, (root, "127.0.0.1", "http://127.0.0.1:8000", port)
        finally:
            manager.stop()


@pytest.mark.parametrize("failure", ["dependencies", "configuration", "start", "interrupted", "readiness", None])
def test_installer_handles_replacement_and_failures(host, failure, monkeypatch, capsys):
    """Readiness must prove each handoff. Old env and logs always survive."""
    manager, args = host
    root = manager.root
    state = root / "updater"
    installer.install(*args)
    capsys.readouterr()
    previous = (state / "current").resolve()
    old_pid = manager.process.pid
    bridge = root / installer.BRIDGE
    files = [installer.UNIT, state / "config.json", bridge / "client.json"]
    saved = [path.read_bytes() for path in files]
    assert [stat.S_IMODE(path.stat().st_mode) for path in files] == [0o600, 0o600, 0o640]
    for name in ("test.private.log", "test.recovery.json"):
        (state / name).write_text("preserved")
    manager.calls.clear()
    manager.fault = failure
    if failure == "dependencies":
        def failed_install(*args):
            raise subprocess.CalledProcessError(1, "pip")
        monkeypatch.setattr(installer, "dependencies", failed_install)
    elif failure == "configuration":
        adapter = root.parent / "bin/docker"
        adapter.write_text(adapter.read_text().replace("workout-tracker:local", "wrong-image"))
    elif failure == "readiness":
        ready = installer.ready

        def fail_once(root, config):
            if (state / "current").resolve() != previous:
                raise RuntimeError("Readiness failed")
            ready(root, config)

        monkeypatch.setattr(installer, "ready", fail_once)
    replacement = (root, args[1], "http://127.0.0.1:8020", args[3])
    if failure:
        with pytest.raises((subprocess.CalledProcessError, InterruptedError, RuntimeError)):
            installer.install(*replacement)
        assert "Host updater verified" not in capsys.readouterr().out
        assert [path.read_bytes() for path in files] == saved
        assert (state / "current").resolve() == previous
        if failure in ("dependencies", "configuration"):
            assert "stop" not in manager.calls
            assert manager.process.pid == old_pid
        else:
            assert "start" in manager.calls
    else:
        installer.install(*replacement)
        assert (state / "current").resolve() != previous
        assert json.loads(files[1].read_text())["app_url"] == replacement[2]
    assert previous.is_dir() and manager.enabled
    installer.ready(root, json.loads(files[1].read_text()))
    for name in ("test.private.log", "test.recovery.json"):
        assert (state / name).read_text() == "preserved"
    calls = (root / "calls.jsonl").read_text()
    assert "migrate-storage" not in calls and '"stop"' not in calls and '"up"' not in calls


def test_install_lock_invalid_address_and_failed_initial_service(host):
    """Errors must not report a working installation or break legacy v4 paths."""
    manager, args = host
    with Engine(manager.root).locked(), pytest.raises(BlockingIOError):
        installer.install(*args)
    with pytest.raises(ValueError):
        installer.install(manager.root, "0.0.0.0", args[2], args[3])
    assert not manager.calls
    manager.fault = "start"
    with pytest.raises(subprocess.CalledProcessError):
        installer.install(*args)
    assert not manager.enabled and not manager.process and not installer.UNIT.exists()
    assert not os.path.lexists(manager.root / "updater/current")
    assert (manager.root / "updater/venv/bin/python").exists()
