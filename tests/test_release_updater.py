# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Version-1 target failure boundaries with real synthetic SQLite and host engine.

Git/Docker are controlled adapters; real Docker coverage is separate. No remote
server, actual update deployment or production database is involved.
"""
import json
import os
from unittest.mock import patch
import pytest
from workout_updater.engine import Engine,UpdateError
from workout_tracker import APP_VERSION, TARGET_SCHEMA_VERSION
from workout_tracker.storage import inspect_storage
from test_phase8_updater import fixture


@pytest.mark.parametrize('source_schema',[12,13,14])
@pytest.mark.parametrize('fault',['ok','fetch','build','migration','startup','readiness'])
def test_release15_update_failure_preserves_original_and_never_restarts_incompatible_image(tmp_path,fault,source_schema):
    """Before activation retain schema12; after activation refuse old-image recovery."""
    root,env=fixture(tmp_path,source_schema)
    env.update(METADATA_VERSION=APP_VERSION,METADATA_SCHEMA=str(TARGET_SCHEMA_VERSION),MODE='ok')
    manifest=root/'data/storage/config/active.json';original=root/'data/storage/data'/json.loads(manifest.read_text())['database'];content=original.read_bytes();selection=manifest.read_bytes()
    with patch.dict(os.environ,env,clear=True),patch('time.sleep'):
        engine=Engine(root);release=engine.check()
        os.environ['MODE']=fault
        if fault=='ok':
            state=engine.install(release['id'],confirm=True,migration_confirm=True)
            assert state['status']=='Completed' and state['installed_version']==APP_VERSION and state['installed_schema']==TARGET_SCHEMA_VERSION
        else:
            with pytest.raises(UpdateError):engine.install(release['id'],confirm=True,migration_confirm=True)
            state=engine.state();assert state['status']=='Failed'
            if fault in ('startup','readiness'):
                assert state['recovered'] is False
                assert inspect_storage(root/'data/storage')['schema_version']==TARGET_SCHEMA_VERSION
                assert manifest.read_bytes()!=selection
            else:
                assert manifest.read_bytes()==selection
                assert inspect_storage(root/'data/storage')['schema_version']==source_schema
            if fault in ('build','migration'):assert state['recovered'] is True
    assert original.read_bytes()==content
    if fault!='fetch':assert list((root/'updater').glob('*.recovery.json'))


def test_code_only_update_verifies_backup_health_and_same_database(tmp_path):
    """Synthetic compatible image metadata and current-schema storage, no migration."""
    root, env = fixture(tmp_path, TARGET_SCHEMA_VERSION)
    env.update(PREVIOUS_APP="1.1.1", METADATA_VERSION=APP_VERSION,
               METADATA_SCHEMA=str(TARGET_SCHEMA_VERSION))
    storage = root / "data/storage"
    selection = storage / "config/active.json"
    original = selection.read_bytes()
    database = storage / "data" / json.loads(original)["database"]
    content = database.read_bytes()
    with patch.dict(os.environ, env, clear=True):
        engine = Engine(root)
        release = engine.check()
        state = engine.install(release["id"], confirm=True)
    assert release["notes_version"] == APP_VERSION and release["notes"]
    assert state["status"] == "Completed" and state["installed_version"] == APP_VERSION
    assert state["backup_id"] and state["installed_schema"] == TARGET_SCHEMA_VERSION
    recovery = json.loads(next((root / "updater").glob("*.recovery.json")).read_text())
    assert recovery["version"] == "1.1.1"
    assert selection.read_bytes() == original and database.read_bytes() == content
    calls = (root / "calls.jsonl").read_text()
    assert "migrate-storage" not in calls and "/health/ready" in calls
