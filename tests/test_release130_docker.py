# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Real isolated image verifies schema 15, source preservation and recovery."""

import os
import pytest
from test_release110_docker import run
from test_release130 import legacy

pytestmark = pytest.mark.skipif(
    os.environ.get("WORKOUT_CONTAINER_TESTS") != "1",
    reason="Opt-in disposable Docker verification",
)


def test_schema15_real_candidate_normalization_backup_restore_and_no_startup_migration(
    tmp_path,
):
    # Only synthetic inputs are built on the host. All upgrade, preservation,
    # startup and restore assertions run in the shipped image.
    person, _, _, ids, config = legacy(tmp_path / "storage")
    script = (
        """
from pathlib import Path
import json
from uuid import uuid4
from unittest.mock import patch
from workout_tracker import create_app, APP_VERSION, TARGET_SCHEMA_VERSION, catalog as c, history as h
from workout_tracker.storage import initialize_storage, database_session, inspect_storage
from workout_tracker.migrations import migrate_storage
from workout_tracker.configuration_protection import capture
from workout_tracker.maintenance import backup, restore
from workout_tracker.database_download import snapshot
"""
        + "person, ids, config = " + repr((person, ids, config)) + "\n"
        + """
root=Path('/fixture/storage')
migrate_storage(root,14)
manifest=root/'config/active.json';selection=manifest.read_bytes()
source=root/'data'/json.loads(selection)['database'];content=source.read_bytes()
app=create_app(dict(TESTING=True,WORKOUT_DATA_ROOT=root))
assert manifest.read_bytes()==selection and source.read_bytes()==content
assert app.test_client().get('/health/ready').status_code==503
migrate_storage(root,15)
assert source.read_bytes()==content and APP_VERSION=='1.4.0' and TARGET_SCHEMA_VERSION==16
with database_session(root) as db:
    assert capture(db)==config
    from workout_tracker import archive_history
    rows=archive_history.effective(db,person,ids[0])[1]
    assert [s['actual_reps'] for s in rows[0]['sets']]==[12]*3
    assert rows[1]['legacy_duration_seconds']==60
    assert [s['actual_duration_seconds'] for s in rows[1]['sets']]==[45,45]
saved=backup(root,uuid4().hex)
assert saved['schema_version']==15
restore(root,saved['id'],uuid4().hex,confirm=True)
inspect_storage(root)
migrate_storage(root,16)
assert inspect_storage(root)['schema_version']==16 and source.read_bytes()==content
with database_session(root) as db:
    rows=h.effective(db,person,ids[0])[1]
    assert [s['actual_duration_seconds'] for s in rows[1]['sets']]==[60,60]
    assert [s['actual_reps'] for s in rows[0]['sets']]==[12]*3
assert list((root/'archives').glob('migration-16-*.json'))
saved=backup(root,uuid4().hex)
assert saved['schema_version']==16
restore(root,saved['id'],uuid4().hex,confirm=True)
app=create_app(dict(TESTING=True,WORKOUT_DATA_ROOT=root))
with patch('workout_tracker.normalized_history.derive',side_effect=AssertionError('Request reconversion')):
    assert app.test_client().get(f'/people/{person}/history').status_code==200
    assert app.test_client().get(f'/people/{person}/progress?range=all').status_code==200
"""
    )
    run(tmp_path, script)
