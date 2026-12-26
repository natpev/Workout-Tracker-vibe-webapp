# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Exercise the real request/maintenance boundaries using disposable storage only."""

from archive_inputs import history as source_history
import json
import re
import shutil
import sqlite3
from uuid import uuid4

import pytest
from werkzeug.exceptions import Conflict

from workout_tracker import (
    body_weight,
    create_app,
    ego_lifts,
    history,
    maintenance,
    storage,
)
from workout_tracker.database_download import snapshot
from workout_tracker.migrations import migrate_storage
from workout_tracker.views import csrf_token

from test_recovery import populated, selected
from test_release110 import setup


def worker(root):
    """Independent app factory, with its own startup generation and cookie jar."""
    return create_app(dict(WORKOUT_DATA_ROOT=root, TESTING=True)).test_client()


def form(client):
    """Use the browser's actual CSRF and file generation."""
    page = client.get("/people")
    assert page.status_code == 200
    token = re.search(r'name="csrf_token" value="([^"]+)"', page.text)[1]
    return {"csrf_token": token, "name": "Synthetic"}


def test_ordinary_checks_are_bounded_and_maintenance_keeps_full_scans(
    native_root, monkeypatch
):
    """Verify query complexity by SQL class, independent of clock speed."""
    observed = []
    connect = sqlite3.connect

    def trace(*args, **kwargs):
        db = connect(*args, **kwargs)
        db.set_trace_callback(lambda statement: observed.append(statement.lower()))
        return db

    monkeypatch.setattr(sqlite3, "connect", trace)
    client = worker(native_root)
    assert "pragma integrity_check" in observed
    observed.clear()
    assert client.post("/people", data=form(client)).status_code == 303
    assert client.get("/settings").status_code == 200
    with storage.database_session(native_root, write=True) as db:
        assert (
            db.in_transaction and db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        )
    assert "pragma application_id" in observed
    assert any("from sqlite_schema" in query for query in observed)
    scans = (
        "integrity_check",
        "foreign_key_check",
        "body_weight_audit",
        "ego_lift_audit",
        "migration_evidence",
        "workout_sessions",
        "basis_transitions",
    )
    assert not any(word in query for query in observed for word in scans)
    for url in ("/health/ready", "/settings/administration"):
        observed.clear()
        assert client.get(url).status_code == 200
        assert all(any(word in query for query in observed) for word in scans)
        assert not any("workout_registry" in query for query in observed)


@pytest.mark.parametrize(
    "damage",
    [
        "missing",
        "linked",
        "wal",
        "traversal",
        "duplicate",
        "unlisted",
        "replaced",
        "schema",
        "application",
        "identity",
        "migration",
        "ddl",
    ],
)
def test_requests_refuse_damaged_or_unexpected_active_selection(native_root, damage):
    """A valid startup, even with a matching version and ID, never authorizes a swap."""
    client = worker(native_root)
    stale = form(client)
    manifest = native_root / "config" / "active.json"
    path = selected(native_root)
    if damage == "missing":
        path.unlink()
    elif damage == "linked":
        copy = path.with_suffix(".copy")
        path.rename(copy)
        path.symlink_to(copy)
    elif damage == "wal":
        path.with_name(path.name + "-wal").touch()
    elif damage == "traversal":
        value = json.loads(manifest.read_text())
        value["database"] = "../data/" + path.name
        manifest.write_text(json.dumps(value))
    elif damage == "duplicate":
        manifest.write_text('{"database":"a","database":"b"}')
    elif damage == "unlisted":
        value = json.loads(manifest.read_text())
        value["database"] = f"schema-16-{value['storage_id']}-{uuid4().hex}.sqlite3"
        shutil.copyfile(path, path.with_name(value["database"]))
        manifest.write_text(json.dumps(value))
    elif damage == "replaced":
        copy = path.with_suffix(".copy")
        shutil.copyfile(path, copy)
        copy.replace(path)
    else:
        with sqlite3.connect(path) as db:
            db.execute(
                {
                    "schema": "PRAGMA user_version=999",
                    "application": "PRAGMA application_id=0",
                    "identity": "UPDATE storage_metadata SET storage_id='wrong'",
                    "migration": "UPDATE schema_migrations SET name='wrong'",
                    "ddl": "DROP TRIGGER ego_audit_no_update",
                }[damage]
            )
    before = {p: p.read_bytes() for p in path.parent.iterdir() if not p.is_symlink()}
    assert client.get("/people").status_code == 503
    assert client.post("/people", data=stale).status_code in (400, 503)
    assert client.get("/health/ready").status_code == 503
    assert before == {
        p: p.read_bytes() for p in path.parent.iterdir() if not p.is_symlink()
    }


def test_idle_worker_follows_multiple_verified_restores_and_rejects_stale_forms(
    native_root,
):
    """Two app instances may observe the same restore at different request boundaries."""
    busy, idle = worker(native_root), worker(native_root)
    stale = form(idle)
    backup = maintenance.backup(native_root, uuid4().hex)
    for _ in range(2):
        assert (
            maintenance.restore(native_root, backup["id"], uuid4().hex, True)["status"]
            == "succeeded"
        )
        assert busy.get("/people").status_code == 200
    assert idle.post("/people", data=stale).status_code == 400
    assert idle.post("/people", data=form(idle)).status_code == 303
    assert "Synthetic" in busy.get("/people").text


def test_restore_after_form_check_before_lock_rejects_writer(native_root):
    """Simulate the gap between CSRF validation and opening a write transaction."""
    app = worker(native_root).application
    backup = maintenance.backup(native_root, uuid4().hex)
    with app.test_request_context("/people", method="POST"):
        token = csrf_token()
        # A different process performs a confirmed restore while this request waits.
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(
                maintenance.restore, native_root, backup["id"], uuid4().hex, True
            ).result()
        assert result["status"] == "succeeded"
        assert csrf_token() == token
        with pytest.raises(Conflict), storage.database_session(native_root, write=True):
            pytest.fail("Stale write transaction opened")


def test_last_release_is_offline_until_explicit_upgrade(tmp_path):
    """Do not let a worker read or change v1.3 data while waiting for the updater."""
    root = tmp_path / "previous"
    storage.initialize_storage(root)
    migrate_storage(root, 15)
    manifest = root / "config/active.json"
    source = selected(root)
    before = manifest.read_bytes(), source.read_bytes()
    client = worker(root)
    for path in ("/", "/health/ready", "/people", "/settings", "/people/a/history"):
        assert client.get(path).status_code == 503
    assert client.post("/people", data={"name": "Blocked"}).status_code == 503
    assert (manifest.read_bytes(), source.read_bytes()) == before
    migrate_storage(root, 16)
    assert client.get("/health/ready").status_code == 503
    assert worker(root).get("/health/ready").json["schema_version"] == 16
    assert source.read_bytes() == before[1]


def test_running_worker_requires_restart_after_explicit_migration(phase4_root):
    """Schema migration differs from a confirmed same-schema restore."""
    client = worker(phase4_root)
    stale = {"name": "Do not create"}
    assert client.get("/health/ready").status_code == 503
    assert client.get("/people").status_code == 503
    assert client.post("/people", data=stale).status_code == 503
    migrate_storage(phase4_root, 16)
    assert client.get("/health/ready").status_code == 503
    assert client.get("/people").status_code == 503
    assert client.post("/people", data=stale).status_code == 503
    assert worker(phase4_root).get("/people").status_code == 200


@pytest.mark.parametrize("damage", ["foreign", "corruption", "ego", "body"])
def test_comprehensive_checks_reject_corruption_and_refuse_damaged_edits(
    native_root, damage
):
    """Restore exact DDL after injecting broken history so schema checks alone cannot catch it."""
    with storage.database_session(native_root, write=True) as db:
        person, _, exercise = setup(db)
        lift = ego_lifts.save(
            db,
            person,
            exercise,
            dict(submission_id=uuid4().hex, weight="30", repetitions="2"),
        )
        reading = body_weight.manual(
            db, person, dict(date="2020-01-01", time="09:00", weight="155.5"), "UTC"
        )
    client = worker(native_root)
    path = selected(native_root)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=OFF")
        if damage == "foreign":
            db.execute("UPDATE body_weights SET person_id='absent'")
        elif damage == "corruption":
            # Replace only this disposable secondary index leaf with an empty
            # one. The healthy table/manifest still open, but integrity_check
            # must detect that the expected index entry disappeared.
            page = db.execute(
                "SELECT rootpage FROM sqlite_schema WHERE name='ego_lifts_person_exercise'"
            ).fetchone()[0]
            size = db.execute("PRAGMA page_size").fetchone()[0]
            with path.open("r+b") as target:
                target.seek((page - 1) * size)
                target.write(
                    b"\x0a\0\0\0\0"
                    + (size % 65536).to_bytes(2, "big")
                    + bytes(size - 7)
                )
        elif damage == "ego":
            db.create_function("deletion_in_progress", 0, lambda: 1)
            db.execute("UPDATE ego_lift_audit SET before_json='{}'")
        else:
            from workout_tracker.unified_schema import UNIFIED_OBJECTS

            db.execute("DROP TRIGGER body_weight_audit_update_protected")
            db.execute("UPDATE body_weight_audit SET after_json='{}'")
            db.execute(UNIFIED_OBJECTS["body_weight_audit_update_protected"])
    before = path.read_bytes()
    reason = dict(
        foreign="foreign key",
        corruption="integrity",
        ego="Ego Lift",
        body="Body-weight",
    )
    with pytest.raises(storage.StorageError, match=reason[damage]):
        storage.inspect_storage(native_root)
    assert client.get("/health/ready").status_code == 503
    with pytest.raises(storage.StorageError):
        worker(native_root)
    with pytest.raises(storage.StorageError):
        snapshot(native_root)
    assert maintenance.backup(native_root, uuid4().hex)["status"] == "failed"
    if damage in ("ego", "body"):
        with (
            pytest.raises(storage.StorageError),
            storage.database_session(native_root, write=True) as db,
        ):
            edit = dict(action="delete", confirm="yes", revision="0")
            if damage == "ego":
                ego_lifts.correct(db, person, lift, edit)
            else:
                body_weight.remove(db, person, reading, edit)
    assert path.read_bytes() == before


def test_legacy_correction_rechecks_its_own_chain(phase4_root):
    """Even pre-basis corrections must never extend an inconsistent history."""
    from workout_tracker.history_schema import HISTORY_OBJECTS

    person, _, workout = populated(phase4_root)
    path = selected(phase4_root)
    with sqlite3.connect(path) as db:
        db.execute("DROP TRIGGER workout_corrections_update_protected")
        db.execute("UPDATE workout_corrections SET before_json='{}'")
        db.execute(HISTORY_OBJECTS["workout_corrections_update_protected"])
    with (
        pytest.raises(storage.StorageError),
        storage.database_session(phase4_root, write=True) as db,
    ):
        source_history.correct(
            db,
            person,
            workout,
            dict(
                confirm="yes",
                correction_revision="1",
                workout_date="2020-01-03",
                workout_time="",
                weight_0="50",
            ),
        )
    with pytest.raises(storage.StorageError):
        storage.inspect_storage(phase4_root)
