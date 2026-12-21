# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Explicit SSH installer for the independent Linux updater, never imported by Flask.

The job lock spans staging, the systemd handoff and both readiness probes.
Each venv stays at its original path. Only the 'current' link changes.
The previous bundle, status, logs and application recovery files stay intact.
"""
from contextlib import contextmanager
import fcntl
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from uuid import uuid4

UNIT = Path("/etc/systemd/system/workout-tracker-updater.service")
BRIDGE = Path("data/storage/config/updater-bridge")


def validate(root, address, app_url, port):
    """Reject paths unsafe for systemd interpolation and any public listener."""
    if root.resolve() != root or not re.fullmatch(r"/[a-zA-Z0-9_./-]+", str(root)):
        raise ValueError("Use a simple, absolute, canonical installation directory.")
    for path in (root / "updater", root / "updater/docker", root / BRIDGE):
        if path.resolve() != path or path.is_symlink():
            raise ValueError("Symlinked updater or storage directory refused.")
    control = root / BRIDGE / "control.sock"
    if len(os.fsencode(control)) >= 104 or (os.path.lexists(control) and not stat.S_ISSOCK(control.lstat().st_mode)):
        raise ValueError("Unsafe or excessively long control socket path.")
    ip = ipaddress.IPv4Address(address)
    if not ip.is_private or ip.is_unspecified or ip.is_multicast:
        raise ValueError("An explicit private IPv4 address is required.")
    app = urlsplit(app_url)
    if (app.scheme != "http" or app.hostname not in (address, "127.0.0.1", "localhost")
            or app.username is not None or app.path not in ("", "/") or app.query or app.fragment):
        raise ValueError("Use a fixed local HTTP application origin.")
    if not 1024 <= port <= 65535 or port == (app.port or 80):
        raise ValueError("Choose a separate status port between 1024 and 65535.")


def dependencies(bundle, deployment):
    """Build and validate only the host dependencies, never the Flask app's full stack."""
    python = bundle / "venv/bin/python"
    subprocess.run([sys.executable, "-I", "-m", "venv", bundle / "venv"], check=True)
    pip = [python, "-I", "-m", "pip"]
    subprocess.run([*pip, "install", "-r", deployment / "requirements-updater.txt"], check=True)
    subprocess.run([*pip, "check"], check=True)
    return python


def prepare(root, bundle, status_url, app_url):
    """Complete all slow or network-dependent work before touching the live unit."""
    app = root / "app"
    deployment = app / "deployment"
    runtime = bundle / "runtime"
    python = dependencies(bundle, deployment)
    shutil.copytree(app / "workout_updater", runtime / "workout_updater",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    env = dict(os.environ, PYTHONPATH=str(runtime), PYTHONDONTWRITEBYTECODE="1",
               DOCKER_CONFIG=str(root / "updater/docker"))
    subprocess.run([python, "-m", "workout_updater", "serve", "--help"],
                   env=env, cwd=runtime, stdout=subprocess.DEVNULL, check=True)
    output = subprocess.check_output(
        [python, "-m", "workout_updater.preflight", root, status_url, app_url],
        env=env, cwd=runtime, text=True,
    )
    return json.loads(output)


def systemctl(*args, check=True):
    """Use systemd only for the fixed host unit and its definition reload."""
    return subprocess.run(["systemctl", *args], check=check, capture_output=True,
                          text=True, timeout=120)


def ready(root, config):
    """Require the service PID on the Unix socket and matching live HTTP status."""
    url = urlsplit(config["status_url"])
    control = root / BRIDGE / "control.sock"
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            pid = int(systemctl("show", "--property=MainPID", "--value", UNIT.name).stdout)
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
                stream.settimeout(1)
                stream.connect(str(control))
                peer = stream.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                if struct.unpack("3i", peer)[0] != pid:
                    raise ValueError("Wrong updater process.")
                stream.sendall(b'{"action":"status"}\n')
                with stream.makefile("rb") as reader:
                    reply = json.loads(reader.readline(1048577))
            connection = http.client.HTTPConnection(url.hostname, url.port, timeout=1)
            try:
                connection.request("GET", "/status.json")
                response = connection.getresponse()
                if (response.status == 200 and reply.get("ok") is True
                        and reply["state"]["status"] == json.loads(response.read(1048577))["status"]):
                    systemctl("is-active", "--quiet", UNIT.name)
                    return
            finally:
                connection.close()
        except InterruptedError:
            raise
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            pass  # Type=simple can be active before the listeners are ready.
        time.sleep(0.25)
    raise RuntimeError("Updater control socket and private status listener did not verify.")


def publish(path, data, mode, group):
    """Write a complete file in place atomically, without following an old link."""
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            os.fchown(fd, 0, group)
            os.fchmod(fd, mode)
            handle.write(data)
            handle.flush()
            os.fsync(fd)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def select(current, target):
    """Only switch between complete bundles under the private updater directory."""
    if target is None:
        current.unlink(missing_ok=True)  # Previous installation used legacy paths.
    else:
        link = current.with_name(uuid4().hex)
        link.symlink_to(target)
        link.replace(current)


@contextmanager
def open_bridge(root):
    """Pin the bridge across the handoff, since its parent belongs to the app user."""
    path = root / BRIDGE
    if path.resolve() != path or path.is_symlink():
        raise ValueError("Unsafe updater bridge.")
    path.mkdir(mode=0o750, exist_ok=True)
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        pinned = Path("/proc/self/fd") / str(fd)
        if pinned.resolve() != path:
            raise ValueError("Updater bridge changed during preparation.")
        yield pinned, fd
    finally:
        os.close(fd)


def activate(root, bundle, config, bridge, bridge_fd):
    """Keep a rollback record before downtime. Never touch application containers."""
    state = root / "updater"
    current = state / "current"
    previous = os.readlink(current) if current.is_symlink() else None
    if ((previous and not re.fullmatch(r"release-[0-9a-f]{32}", previous))
            or (current.exists() and not previous)
            or (previous and current.resolve() != state / previous)):
        raise ValueError("Unsafe updater selection.")
    unit = (root / "app/deployment" / (UNIT.name + ".in")).read_text()
    unit = unit.replace("$STATE", str(state)).replace("$ROOT_DIR", str(root))
    gid = config["gid"]
    files = {
        state / "config.json": (json.dumps(config).encode(), 0o600, 0),
        bridge / "client.json": (json.dumps(dict(status_url=config["status_url"])).encode(), 0o640, gid),
        UNIT: (unit.encode(), 0o600, 0),
    }
    backup = bundle / "previous"
    backup.mkdir(mode=0o700)
    saved = {}
    for path in files:
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError("Unsafe updater file.")
        if path.exists():
            info = path.stat()
            saved[path] = (path.read_bytes(), stat.S_IMODE(info.st_mode), info.st_gid)
            (backup / path.name).write_bytes(saved[path][0])
    active = systemctl("is-active", UNIT.name, check=False).stdout.strip()
    if active not in ("active", "inactive", "failed", "unknown"):
        raise RuntimeError("Wait for systemd to finish changing the previous updater.")
    running = active == "active"
    if running and (UNIT not in saved or state / "config.json" not in saved):
        raise RuntimeError("Cannot safely restore the existing host service.")
    enabled = systemctl("is-enabled", "--quiet", UNIT.name, check=False).returncode == 0
    old_group = bridge.stat().st_gid
    (backup / "selection.json").write_text(json.dumps(
        dict(previous=previous, running=running, enabled=enabled, bridge_group=old_group)))
    starting = False
    try:
        if UNIT in saved:
            systemctl("stop", UNIT.name)
        os.fchown(bridge_fd, 0, gid)
        os.fchmod(bridge_fd, 0o750)
        select(current, bundle.name)
        for path, values in files.items():
            publish(path, *values)
        systemctl("daemon-reload")
        starting = True
        systemctl("enable", "--now", UNIT.name)
        ready(root, config)
    except BaseException:
        # Even a cancelled enable may have started the candidate. Stop it before
        # restoring the old selection, then verify the old service independently.
        print(f"Service installation failed. Previous settings retained under {backup}.", file=sys.stderr)
        if starting:
            # A broken unit can fail to load altogether. In that case there
            # is no candidate process to stop, but its files still need undoing.
            stopped = systemctl("stop", UNIT.name, check=False)
            if stopped.returncode:
                status = systemctl("is-active", UNIT.name, check=False).stdout.strip()
                if status not in ("inactive", "failed", "unknown"):
                    raise RuntimeError("Cannot confirm candidate stopped. Inspect the host service.")
            if not enabled:
                systemctl("disable", UNIT.name, check=False)
        select(current, previous)
        os.fchown(bridge_fd, 0, old_group)
        for path in files:
            if path in saved:
                publish(path, *saved[path])
            else:
                path.unlink(missing_ok=True)
        systemctl("daemon-reload")
        if running:
            systemctl("start", UNIT.name)
            ready(root, json.loads(saved[state / "config.json"][0]))
            print("Previous host service restored and verified.", file=sys.stderr)
        raise


def install(root, address, app_url, port):
    """Serialize replacement with emergency and browser jobs via their same lock."""
    validate(root, address, app_url, port)
    state = root / "updater"
    status_url = f"http://{address}:{port}/status"
    fd = os.open(root / ".workout-update.lock", os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state.mkdir(mode=0o700, exist_ok=True)
        os.chown(state, 0, 0, follow_symlinks=False)
        state.chmod(0o700)
        (state / "docker").mkdir(mode=0o700, exist_ok=True)
        source = Path(os.environ.get("DOCKER_CONFIG", "/root/.docker")) / "config.json"
        target = state / "docker/config.json"
        if source.is_file() and not source.is_symlink() and not os.path.lexists(target):
            publish(target, source.read_bytes(), 0o600, 0)
        bundle = state / ("release-" + uuid4().hex)
        bundle.mkdir(mode=0o700)
        config = prepare(root, bundle, status_url, app_url)
        with open_bridge(root) as (bridge, bridge_fd):
            activate(root, bundle, config, bridge, bridge_fd)
    print(f"Host updater verified. Application remains at {app_url}. Read-only progress: {status_url}")
    print("Anyone on the trusted LAN who can reach the app may confirm updates and deletion.")


def interrupted(signum, frame):
    """Convert normal SSH interruption into a failure that can run rollback."""
    for sig in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, signal.SIG_IGN)
    raise InterruptedError("Updater replacement interrupted.")


if __name__ == "__main__":
    if os.geteuid() != 0:
        sys.exit("Explicit host installation requires root over SSH.")
    os.umask(0o077)
    for sig in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, interrupted)
    install(Path(sys.argv[1]), sys.argv[2], sys.argv[3], int(sys.argv[4]))
