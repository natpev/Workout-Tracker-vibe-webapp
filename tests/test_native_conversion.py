# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Exercise real released storage and activation on disposable databases."""

import json
from unittest.mock import patch
from uuid import uuid4

import pytest
from workout_tracker import catalog, history, native_history, workouts
from workout_tracker.maintenance import backup, restore
from workout_tracker.migrations import migrate_storage
from workout_tracker.storage import (
    initialize_storage,
    inspect_storage,
    database_session,
    StorageError,
)
from test_release130 import legacy, selected
from test_basis import legacy_fixture


def report(root):
    (path,) = (root / "archives").glob("migration-16-*.json")
    assert path.stat().st_mode & 0o077 == 0
    return json.loads(path.read_text())


def test_verified_form_counts_and_zeroes(tmp_path):
    root = tmp_path / "forms"
    initialize_storage(root)
    migrate_storage(root, 15)
    with database_session(root, write=True) as db:
        person = catalog.create_person(db, "Synthetic")
        routine = catalog.create_routine(db, person, "Mixed")
        for i in range(7):
            catalog.add_entry(
                db,
                person,
                routine,
                dict(
                    name=f"Exercise {i}",
                    capabilities=2,
                    target_sets="2",
                    target_reps="15",
                ),
            )
        expected = set()
        for i in range(32):
            form = history.prepare(
                db,
                person,
                routine,
                dict(workout_date="2020-01-01", workout_time=""),
                "UTC",
            )
            if i < 30:
                values = {
                    f"status_{j}_{k}": "skipped" for j in range(7) for k in range(2)
                }
                values.update(status_0_0="completed", reps_0_0="0")
                expected.add(history.complete_historical(db, person, form, values))
        draft, _ = workouts.start(db, person, routine, "UTC")
    original = selected(root)
    content = original.read_bytes()
    migrate_storage(root, 16)
    assert original.read_bytes() == content and selected(root) != original
    details = report(root)
    assert details["cases"]["6"] == dict(
        submitted_forms=30,
        preserved_snapshots=210,
        deleted_forms=2,
        deleted_snapshots=14,
    )
    assert details["outcome"] == "activated"
    assert not migrate_storage(root, 16)["changed"]
    with database_session(root) as db:
        completed = native_history.read(db, person)
        assert {p["id"] for p, _ in completed} == expected
        assert len(completed) == 30
        for parent, entries in completed:
            assert (
                parent["occurred_at"] is None and parent["workout_date"] == "2020-01-01"
            )
            assert len(entries) == 7 and entries[0]["sets"][0]["actual_reps"] == 0
            assert all(
                e["target_sets"] == 2 and e["target_reps"] == 15 for e in entries
            )
            assert all(
                e["sets"][1]
                == dict(
                    status="skipped", actual_reps=None, actual_duration_seconds=None
                )
                for e in entries
            )
        pending = native_history.read(db, person, draft, "draft")[1]
        assert all(
            s["status"] == "incomplete" and s["actual_reps"] is None
            for e in pending
            for s in e["sets"]
        )
        tables = {
            r[0]
            for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")
        }
        assert not any(t.startswith(("historical_", "normalized_")) for t in tables)
        assert tables.isdisjoint(
            {"workout_registry", "exercise_weight_basis", "workout_weighin_prompts"}
        )
        for table in tables:
            cols = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
            assert cols.isdisjoint(
                {
                    "weight_meaning",
                    "measurement_type",
                    "actual_reps_json",
                    "reps_required",
                }
            )
            if table != "workout_sets":
                assert "actual_duration_seconds" not in cols
    saved = backup(root, uuid4().hex)
    assert saved["status"] == "verified"
    restore(root, saved["id"], uuid4().hex, True)
    assert inspect_storage(root)["schema_version"] == 16


def test_legacy_measurements(tmp_path):
    root = tmp_path / "legacy"
    person, _, _, ids, _ = legacy(root)
    migrate_storage(root, 16)
    with database_session(root) as db:
        first = native_history.read(db, person, ids[0])[1]
        assert [s["actual_reps"] for s in first[0]["sets"]] == [12] * 3
        assert first[1]["target_duration_seconds"] == 45
        assert [s["actual_duration_seconds"] for s in first[1]["sets"]] == [60] * 2
        assert [s["actual_duration_seconds"] for s in first[2]["sets"]] == [65] * 2
        assert first[2]["actual_weight_tenths_lb"] == 300
        explicit = native_history.read(db, person, ids[1])[1]
        assert [s["actual_reps"] for s in explicit[0]["sets"]] == [12, 10, 0]
        skipped = native_history.read(db, person, ids[2])[1]
        assert all(
            s["status"] == "skipped"
            and s["actual_reps"] is None
            and s["actual_duration_seconds"] is None
            for e in skipped
            for s in e["sets"]
        )
        assert report(root)["inferred"] == [
            dict(entry_id=first[0]["id"], repetition_sets=[1, 2, 3])
        ]


def test_previous_conversions_and_audit_evidence(tmp_path):
    fixture = legacy_fixture(tmp_path)
    root = fixture["root"]
    migrate_storage(root, 15)
    with database_session(root) as db:
        before = [
            dict(row)
            for row in db.execute(
                "SELECT * FROM workout_corrections WHERE workout_id=? ORDER BY revision",
                (fixture["first"],),
            )
        ]
    migrate_storage(root, 16)
    with database_session(root) as db:
        parent, rows = native_history.read(db, fixture["a"], fixture["first"])
        assert (
            rows[0]["actual_weight_tenths_lb"] == 250
            and rows[0]["weight_basis"] == "per_side"
        )
        assert parent["correction_revision"] == len(before) == 3
        evidence = db.execute(
            "SELECT record_json FROM migration_evidence WHERE kind='session' AND source_id=?",
            (parent["id"],),
        ).fetchone()
        assert json.loads(evidence[0])["corrections"] == before
        assert db.execute("SELECT count(*) FROM basis_assignments").fetchone()[0] == 14


def test_failed_projection_preserves_original(tmp_path):
    root = tmp_path / "bad"
    legacy(root)
    migrate_storage(root, 15)
    source = selected(root)
    original = source.read_bytes()
    from workout_tracker import native_conversion

    convert = native_conversion.upgrade

    def corrupt(db, report):
        projection = convert(db, report)
        db.execute("UPDATE exercise_defaults SET target_reps=13 WHERE capabilities=3")
        db.commit()
        return projection

    with (
        patch.object(native_conversion, "upgrade", side_effect=corrupt),
        pytest.raises(StorageError, match="projection"),
    ):
        migrate_storage(root, 16)
    assert selected(root) == source and source.read_bytes() == original
    assert inspect_storage(root)["schema_version"] == 15
    assert report(root)["outcome"] == "failed"
