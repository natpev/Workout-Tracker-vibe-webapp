# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Read-only installer check run from a new, isolated updater environment.

Reuse the real engine's checkout and Compose checks, then exercise packaged
status handlers in memory. Do not start a second service or read workout data.
"""
import json
import sys
from urllib.parse import urlsplit

from .engine import Engine, RUNNING, UpdateError
from .service import status_app


def check(root, status_url, app_url):
    """Return only the fixed service settings, never private Compose output."""
    engine = Engine(root)
    if engine.state().get("status") in RUNNING:
        raise UpdateError("Inspect the interrupted update before replacing the host service.")
    services = engine.preflight()["services"]
    uid, gid = map(int, services["web"]["user"].split(":"))
    engine.config = dict(root=root, uid=uid, gid=gid, status_url=status_url, app_url=app_url)
    client = status_app(engine).test_client()
    origin = "http://" + urlsplit(status_url).netloc
    for path in ("/status", "/status.json", "/status.css", "/status.js"):
        if client.get(path, base_url=origin).status_code != 200:
            raise UpdateError("Replacement updater status check failed.")
    return engine.config


if __name__ == "__main__":
    print(json.dumps(check(*sys.argv[1:])))
