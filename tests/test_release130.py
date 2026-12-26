# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Schema-15 normalization rehearsals use only synthetic copied databases."""

from archive_inputs import catalog as source_catalog
from archive_inputs import workouts as source_workouts
from archive_inputs import history as source_history
import json
import sqlite3
from pathlib import Path
from unittest.mock import patch
import pytest
from workout_tracker import catalog as c, history as h, workouts as w, create_app
from workout_tracker.storage import (
    initialize_storage,
    database_session,
    inspect_storage,
    StorageError,
)
from workout_tracker.migrations import migrate_storage
from workout_tracker.maintenance import backup, restore
from workout_tracker.configuration_protection import capture
from workout_tracker.historical_forms import values_for_rows
from workout_tracker.presentation import clock
from uuid import uuid4


def selected(root):
    return (
        root
        / "data"
        / json.loads((root / "config/active.json").read_text())["database"]
    )


def legacy(root, version=10):
    initialize_storage(root)
    migrate_storage(root, 9)
    with database_session(root, write=True) as db:
        person = c.create_person(db, "A")
        other = c.create_person(db, "B")
        routine = c.create_routine(db, person, "Old routine")
        for name, kind in (
            ("Row", "weight"),
            ("Plank", "time"),
            ("Hold", "weight_duration"),
        ):
            source_catalog.add_entry(
                db,
                person,
                routine,
                dict(
                    name=name,
                    measurement_type=kind,
                    target_sets="3" if kind == "weight" else "2",
                    target_reps="12",
                    seconds="45",
                    weight_basis="total",
                    weight_meaning="Total weight" if kind != "time" else "",
                ),
            )
        ids = []
        for index, values in enumerate(
            (
                dict(
                    weight_0="60",
                    minutes_1="1",
                    seconds_1="0",
                    weight_2="30",
                    seconds_2="65",
                ),
                dict(confirm_all_skipped="yes"),
            )
        ):
            form = source_history.prepare(
                db,
                person,
                routine,
                dict(workout_date=f"2020-01-0{index + 1}", workout_time=""),
                "UTC",
            )
            ids.append(source_history.complete_historical(db, person, form, values))
    migrate_storage(root, 10)
    with database_session(root, write=True) as db:
        form = source_history.prepare(
            db, person, routine, dict(workout_date="2020-01-03", workout_time=""), "UTC"
        )
        explicit = source_history.complete_historical(
            db,
            person,
            form,
            dict(weight_0="70", reps_0_0="12", reps_0_1="10", reps_0_2="0"),
        )
        ids.insert(1, explicit)
        before = capture(db)
    return person, other, routine, ids, before


def test_normalization_originals_provenance_and_corrections(tmp_path):
    root = tmp_path / "legacy"
    person, other, routine, ids, config = legacy(root)
    original = selected(root)
    content = original.read_bytes()
    with database_session(root) as db:
        raw = [source_history.effective(db, person, i) for i in ids]
    migrate_storage(root, 15)
    assert original.read_bytes() == content and selected(root) != original
    assert migrate_storage(root, 15)["changed"] is False
    with database_session(root, write=True) as db:
        assert capture(db) == config
        first = source_history.effective(db, person, ids[0])[1]
        assert [s["actual_reps"] for s in first[0]["sets"]] == [12] * 3
        assert [o["actual_reps"] for o in first[0]["origins"]] == ["prescription"] * 3
        assert first[1]["legacy_duration_seconds"] == 60
        assert [s["actual_duration_seconds"] for s in first[1]["sets"]] == [45, 45]
        assert (
            first[2]["legacy_duration_seconds"] == 65
            and first[2]["actual_weight_tenths_lb"] == 300
        )
        assert source_history.effective(db, person, ids[1])[1][0]["sets"][-1]["actual_reps"] == 0
        assert all(
            s["status"] == "skipped"
            for r in source_history.effective(db, person, ids[2])[1]
            for s in r["sets"]
        )
        assert not source_history.all_completed(db, other)
        for identity, (_, oldrows) in zip(ids, raw):
            assert [
                {k: r[k] for k in old}
                for r, old in zip(source_history.original(db, person, identity)[1], oldrows)
            ] == oldrows
        parent, rows = source_history.effective(db, person, ids[0])
        form = values_for_rows(parent, rows, True, clock)
        form.update(confirm="yes", reps_0_2="8")
        source_history.correct(db, person, ids[0], form)
        current = source_history.effective(db, person, ids[0])[1]
        assert current[0]["sets"][-1]["actual_reps"] == 8
        assert current[0]["origins"][-1]["actual_reps"] == "recorded"
        assert current[1]["legacy_duration_seconds"] == 60
        assert current[1]["prefer_legacy_duration"] is True
        assert [
            {k: r[k] for k in old}
            for r, old in zip(source_history.original(db, person, ids[0])[1], raw[0][1])
        ] == raw[0][1]
        source_history.validate_chain(db, person, ids[0])
    inspect_storage(root)


@pytest.mark.parametrize("version", [11, 12, 13, 14])
def test_supported_archive_upgrade(tmp_path, version):
    # Seed genuine old observations, retain each intermediate archive explicitly.
    root = tmp_path / "a"
    person, _, _, ids, _ = legacy(root)
    migrate_storage(root, version)
    original = selected(root)
    before = original.read_bytes()
    migrate_storage(root, 15)
    assert original.read_bytes() == before
    with database_session(root) as db:
        assert len(source_history.effective(db, person, ids[0])[1][0]["sets"]) == 3


def test_failed_candidate_and_provenance_damage(tmp_path):
    root = tmp_path / "a"
    person, _, _, ids, _ = legacy(root)
    before = selected(root)
    selection = (root / "config/active.json").read_bytes()
    content = before.read_bytes()
    with patch(
        "workout_tracker.normalized_history.derive",
        side_effect=ValueError("synthetic"),
    ):
        with pytest.raises(StorageError, match="Legacy entry"):
            migrate_storage(root, 15)
    assert (
        selection == (root / "config/active.json").read_bytes()
        and content == before.read_bytes()
    )
    migrate_storage(root, 15)
    with database_session(root, write=True) as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE normalized_historical_entries SET result_json='{}'")
        db.create_function("normalization_in_progress", 0, lambda: 1)
        db.execute("UPDATE normalized_historical_entries SET result_json='{}'")
    with pytest.raises(StorageError):
        inspect_storage(root)


def test_charts_and_compact_previous(tmp_path):
    root = tmp_path / "a"
    person, _, routine, ids, _ = legacy(root)
    migrate_storage(root, 16)
    with database_session(root, write=True) as db:
        assert (
            w.latest_measurement(source_history.effective(db, person, ids[0])[1][0])
            == "60 lbs - Reps: 12-12-12"
        )
        # Add a modern occurrence using the same permanent definition and meaning.
        form = source_history.prepare(
            db, person, routine, dict(workout_date="2020-02-01", workout_time=""), "UTC"
        )
        values = dict(weight_0="75", weight_2="40")
        for e, count in ((0, 3), (1, 2), (2, 2)):
            for s in range(count):
                values[f"status_{e}_{s}"] = "completed"
                if e == 0:
                    values[f"reps_{e}_{s}"] = "12"
                else:
                    values[f"seconds_{e}_{s}"] = str(62 - s)
        source_history.complete_historical(db, person, form, values)
        charts = h.chart_series(db, person, {})
        assert not any(x["kind"] == "reps" for x in charts)
        row = next(x for x in charts if x["name"] == "Row")
        assert [p["raw"] for p in row["points"]] == [600, 700, 750]
        plank = next(x for x in charts if x["name"] == "Plank")
        assert [p["raw"] for p in plank["points"]] == [60, 62]
        assert plank["points"][0]["label"] == "Set 1: 1:00"
        assert "Set 1" in plank["points"][-1]["label"]
    inspect_storage(root)


def test_live_completion_and_restored_schema14_archive(tmp_path):
    root = tmp_path / "a"
    person, _, routine, _, _ = legacy(root)
    # A genuine legacy schema-10 draft still requires real reps on completion.
    with database_session(root, write=True) as db:
        sid, _ = source_workouts.start(db, person, routine, "UTC")
        for index, measurements in enumerate(
            (
                dict(weight="22.5", reps_0="12", reps_1="10", reps_2="0"),
                dict(seconds="60"),
                dict(weight="30", seconds="65"),
            )
        ):
            row = source_workouts.entries(db, person, sid)[index]
            payload = dict(
                entry_id=row["id"],
                revision=str(w.session(db, person, sid)["revision"]),
                current_position=str(index),
                **measurements,
            )
            source_workouts.update(db, person, sid, payload)
        payload["revision"] = str(w.session(db, person, sid)["revision"])
        source_workouts.finish(db, person, sid, payload)
    migrate_storage(root, 14)
    saved = backup(root, uuid4().hex)
    migrate_storage(root, 15)
    with database_session(root, write=True) as db:
        row = source_history.effective(db, person, sid)[1][0]
        assert w.latest_measurement(row) == "22.5 lbs - Reps: 12-10-0"
        before = capture(db)
    # An old archive is restored into a disposable compatible application first.
    other = tmp_path / "restored"
    import shutil

    shutil.copytree(root, other)
    manifest = json.loads((other / "config/active.json").read_text())
    # Select the retained schema-14 source in this offline synthetic rehearsal.
    source = next((other / "data").glob("schema-14-*.sqlite3"))
    manifest["database"] = source.name
    (other / "config/active.json").write_text(json.dumps(manifest))
    restore(other, saved["id"], uuid4().hex, confirm=True)
    migrate_storage(other, 15)
    with database_session(other) as db:
        assert capture(db) == before
        assert (
            w.latest_measurement(source_history.effective(db, person, sid)[1][0])
            == "22.5 lbs - Reps: 12-10-0"
        )
    inspect_storage(other)


def test_preexisting_audit_new_duration_correction_and_deletion(tmp_path):
    root = tmp_path / "a"
    person, _, routine, ids, _ = legacy(root)
    with database_session(root, write=True) as db:
        from test_history import correction_payload

        source_history.correct(
            db, person, ids[0], correction_payload(db, person, ids[0], weight_0="65")
        )
        audits = [tuple(r) for r in db.execute("SELECT * FROM workout_corrections")]
    migrate_storage(root, 15)
    with database_session(root, write=True) as db:
        assert [
            tuple(r) for r in db.execute("SELECT * FROM workout_corrections")
        ] == audits
        parent, rows = source_history.effective(db, person, ids[0])
        values = values_for_rows(parent, rows, True, clock)
        values["confirm"] = "yes"
        with pytest.raises(c.ValidationError, match="No corrected"):
            source_history.correct(db, person, ids[0], values)
        values["seconds_1_1"] = "75"
        source_history.correct(db, person, ids[0], values)
        assert source_history.original(db, person, ids[0])[1][1]["actual_duration_seconds"] == 60
    inspect_storage(root)
    migrate_storage(root, 16)
    with database_session(root, write=True) as db:
        from workout_tracker import deletions as d

        exercise = rows[2]["exercise_id"]
        impact = d.impact(db, "exercise", exercise, person)
        d.delete_exercise(
            db,
            person,
            exercise,
            dict(revision=impact["revision"], confirm="yes", phrase="DELETE"),
        )
        source_history.validate_chain(db, person, ids[0])
        plank = next(
            chart
            for chart in h.chart_series(db, person, {})
            if chart["name"] == "Plank"
        )
        assert plank["points"][0]["raw"] == 75
    inspect_storage(root)


def test_corrected_normalized_provenance_chain_cannot_be_forged(tmp_path):
    root = tmp_path / "a"
    person, _, _, ids, _ = legacy(root)
    migrate_storage(root, 15)
    with database_session(root, write=True) as db:
        parent, rows = source_history.effective(db, person, ids[0])
        values = values_for_rows(parent, rows, True, clock)
        values.update(confirm="yes", reps_0_1="7")
        source_history.correct(db, person, ids[0], values)
        audit = db.execute(
            "SELECT * FROM workout_corrections ORDER BY revision DESC LIMIT 1"
        ).fetchone()
        after = json.loads(audit["after_json"])
        after["entries"][0]["normalized"]["origins"][1]["actual_reps"] = "prescription"
        db.create_function("deletion_in_progress", 0, lambda: 1)
        db.execute(
            "UPDATE workout_corrections SET after_json=? WHERE id=?",
            (h.json_text(after), audit["id"]),
        )
    with pytest.raises(StorageError):
        inspect_storage(root)


def test_semantics_and_longest_sets_are_independent_of_capabilities(native_root):
    with database_session(native_root, write=True) as db:
        from test_release110 import setup

        person, routine, exercise = setup(db, caps=7)
        form = h.prepare(
            db, person, routine, dict(workout_date="2020-01-01", workout_time=""), "UTC"
        )
        h.complete_historical(
            db,
            person,
            form,
            dict(
                weight_0="40",
                status_0_0="completed",
                reps_0_0="0",
                seconds_0_0="62",
                status_0_1="completed",
                reps_0_1="10",
                seconds_0_1="61",
                status_0_2="skipped",
            ),
        )
        completed = h.all_completed(db, person)
        parent, rows = completed[0]
        import copy

        variant = copy.deepcopy(rows[0])
        rows[0]["weight_meaning"] = " Total Weight "
        variant["weight_meaning"] = "total   weight"
        variant["id"] = "different occurrence"
        variant["position"] = 1
        same = copy.deepcopy(variant)
        same["weight_basis"] = "per_side"
        different = copy.deepcopy(variant)
        different["exercise_id"] = "another permanent ID"
        charts = h.chart_series(
            db, person, {}, completed=[(parent, [rows[0], variant, same, different])]
        )
        weights = [c for c in charts if c["kind"] == "weight"]
        assert len(weights) == 3 and len(weights[0]["points"]) == 2
        assert all(p["raw"] == 400 for c in weights for p in c["points"])
        duration = next(c for c in charts if c["kind"] == "time")
        assert [p["raw"] for p in duration["points"]] == [62, 62]
        assert all("Set 1" in p["label"] for p in duration["points"])
        assert not any(c["kind"] == "reps" for c in charts)


def test_normalized_reports_csv_and_date_correction_keep_original_time(tmp_path):
    root = tmp_path / "a"
    person, _, routine, ids, _ = legacy(root)
    migrate_storage(root, 15)
    with database_session(root, write=True) as db:
        parent, rows = source_history.effective(db, person, ids[0])
        from workout_tracker.csv_export import wide_csv
        from workout_tracker import reports

        # Inspect the historical source directly before running the native export.
        assert [s["actual_duration_seconds"] for s in rows[1]["sets"]] == [45,45]
        assert rows[1]["sets"][0]["actual_duration_seconds"]==45
        assert rows[1]["legacy_duration_seconds"]==60
        assert rows[1]["origins"][0]["actual_duration_seconds"]=="prescription"
        values = values_for_rows(parent, rows, True, clock)
        values.update(confirm="yes", workout_date="2020-01-09")
        source_history.correct(db, person, ids[0], values)
        assert source_history.effective(db, person, ids[0])[0]["workout_date"] == "2020-01-09"
        assert source_history.effective(db, person, ids[0])[1][1]["prefer_legacy_duration"] is True
    migrate_storage(root,16)
    with database_session(root) as db:
        report = reports.build(dict(c.person(db,person)),source_history.all_completed(db,person),
                               "2020-01-01","2020-12-31","UTC")
        plank=[r for r in report["rows"] if r["exercise_name"]=="Plank" and r["workout_id"]==ids[0]]
        assert [r["actual_duration_seconds"] for r in plank]==[60,60]
        assert [r["target_duration_seconds"] for r in plank]==[45,45]
        assert all(r["date"]=="2020-01-09" for r in plank)
        assert "legacy_exercise_duration_seconds" not in plank[0]
        text=wide_csv(db,person,{},[r["exercise_id"] for r in rows])
        assert "Original Exercise Duration" not in text and "1:00; 1:00" in text
    inspect_storage(root)


def test_schema14_household_configuration_and_independent_data_are_exact(root110):
    from workout_tracker import (
        body_weight,
        ego_lifts,
        exercise_icons,
        garmin,
        preferences,
    )
    from test_release110 import setup

    with database_session(root110, write=True) as db:
        person, routine, exercise = setup(db, sets=2)
        other = c.create_person(db, "Independent person")
        copied = source_catalog.copy_routine(db, person, routine, other, "Independent routine")
        db.execute(
            "UPDATE routine_exercises SET target_sets=5,target_reps=7 WHERE routine_id=?",
            (copied,),
        )
        body_weight.manual(
            db, person, dict(date="2020-01-01", time="09:00", weight="123.456"), "UTC"
        )
        from archive_fixtures import archived_lift
        archived_lift(db, person, exercise)
        exercise_icons.update(
            db,
            exercise,
            "start",
            b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path d="M0 0L10 10"/></svg>',
        )
        before = capture(db)
        tables = (
            "ego_lifts",
            "ego_lift_audit",
            "body_weights",
            "body_weight_audit",
            "exercise_icons",
        )
        independent = {
            t: [tuple(r) for r in db.execute(f"SELECT * FROM {t} ORDER BY 1")]
            for t in tables
        }
    preferences.set_color(root110, person, "purple")
    with garmin.storage_lock(root110, exclusive=True) as locked:
        garmin.write(
            locked,
            dict(
                version=1,
                people={
                    person: dict(
                        connected=False,
                        key="synthetic-private-key",
                        token="synthetic-private-token",
                    )
                },
            ),
        )
    secrets = (root110 / "config/garmin-private.json").read_bytes()
    prefs = (root110 / "config/person-preferences.json").read_bytes()
    source = selected(root110)
    original = source.read_bytes()
    migrate_storage(root110, 15)
    assert source.read_bytes() == original
    assert (root110 / "config/garmin-private.json").read_bytes() == secrets
    assert (root110 / "config/person-preferences.json").read_bytes() == prefs
    with database_session(root110) as db:
        assert capture(db) == before
        for table in tables:
            assert [
                tuple(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY 1")
            ] == independent[table]
    inspect_storage(root110)


@pytest.mark.parametrize("version", [1, 4, 8, 9, 10, 11, 12, 13, 14])
def test_empty_released_archive_upgrade_paths(tmp_path, version):
    root = tmp_path / "archive"
    initialize_storage(root)
    if version > 1:
        migrate_storage(root, version)
    original = selected(root)
    content = original.read_bytes()
    migrate_storage(root, 15)
    assert original.read_bytes() == content
    assert inspect_storage(root)["schema_version"] == 15


def test_unclassified_basis_is_not_guessed_by_measurement_conversion(tmp_path):
    root = tmp_path / "unclassified"
    initialize_storage(root)
    migrate_storage(root, 9)
    with database_session(root, write=True) as db:
        person = c.create_person(db, "Unclassified")
        routine = c.create_routine(db, person, "Routine")
        source_catalog.add_entry(
            db,
            person,
            routine,
            dict(
                name="Unknown equipment",
                measurement_type="weight",
                target_sets="2",
                target_reps="15",
            ),
        )
    original = selected(root)
    content = original.read_bytes()
    manifest = (root / "config/active.json").read_bytes()
    with pytest.raises(StorageError):
        migrate_storage(root, 15)
    assert (
        original.read_bytes() == content
        and (root / "config/active.json").read_bytes() == manifest
    )


def test_archived_basis_conversions_and_new_set_corrections_remain_exact(tmp_path):
    from test_basis import legacy_fixture
    from workout_tracker.weight_statistics import workout_total

    x = legacy_fixture(tmp_path)
    migrate_storage(x["root"], 15)
    assert x["original"].read_bytes() == x["source"]
    with database_session(x["root"], write=True) as db:
        parent, rows = source_history.effective(db, x["a"], x["first"])
        assert rows[0]["weight_basis"] == "per_side"
        assert rows[0]["actual_weight_tenths_lb"] == 250
        assert workout_total(rows) == 1800
        values = values_for_rows(parent, rows, True, clock)
        values.update(
            confirm="yes", weight_0="26", reps_0_0="12", reps_0_1="10", reps_0_2="0"
        )
        source_history.correct(db, x["a"], x["first"], values)
        current = source_history.effective(db, x["a"], x["first"])[1]
        assert current[0]["actual_weight_tenths_lb"] == 260
        assert current[0]["weight_basis"] == "per_side"
        assert current[0]["sets"][-1]["actual_reps"] == 0
        assert source_history.audit(db, x["a"], x["first"])[-1]["revision"] == 4
    inspect_storage(x["root"])


def test_skipped_legacy_entries_can_receive_real_set_corrections(tmp_path):
    root = tmp_path / "a"
    person, _, _, ids, _ = legacy(root)
    migrate_storage(root, 15)
    with database_session(root, write=True) as db:
        parent, rows = source_history.effective(db, person, ids[2])
        values = values_for_rows(parent, rows, True, clock)
        values.update(
            confirm="yes",
            weight_0="50",
            status_0_0="completed",
            reps_0_0="0",
            status_1_0="completed",
            seconds_1_0="60",
            weight_2="30",
            status_2_0="completed",
            seconds_2_0="65",
        )
        source_history.correct(db, person, ids[2], values)
        current = source_history.effective(db, person, ids[2])[1]
        assert current[0]["sets"][0]["actual_reps"] == 0
        assert current[1]["sets"][0]["actual_duration_seconds"] == 60
        assert current[1]["legacy_duration_seconds"] is None
        assert current[2]["sets"][0]["actual_duration_seconds"] == 65
        assert current[2]["legacy_duration_seconds"] is None
        assert source_history.original(db, person, ids[2])[1][1]["actual_duration_seconds"] is None
    inspect_storage(root)


def test_materialized_result_corruption_cannot_authorize_a_correction(tmp_path):
    root = tmp_path / "a"
    person, _, _, ids, _ = legacy(root)
    migrate_storage(root, 15)
    with database_session(root, write=True) as db:
        item = db.execute(
            "SELECT n.* FROM normalized_historical_entries n JOIN historical_entries e ON e.id=n.entry_id WHERE n.workout_id=? AND e.measurement_type='weight'",
            (ids[0],),
        ).fetchone()
        value = json.loads(item["result_json"])
        value["sets"][0]["actual_reps"] = 99
        # Inject a valid-shaped but false value into this disposable derived row.
        db.create_function("normalization_in_progress", 0, lambda: 1)
        db.execute(
            "UPDATE normalized_historical_entries SET result_json=? WHERE entry_id=?",
            (h.json_text(value), item["entry_id"]),
        )
        db.create_function("normalization_in_progress", 0, lambda: 0)
    with database_session(root, write=True) as db:
        parent, rows = source_history.effective(db, person, ids[0])
        values = values_for_rows(parent, rows, True, clock)
        values.update(confirm="yes", weight_0="70")
        count = db.execute("SELECT count(*) FROM workout_corrections").fetchone()[0]
        with pytest.raises(StorageError, match="Normalized history changed"):
            source_history.correct(db, person, ids[0], values)
        assert (
            db.execute("SELECT count(*) FROM workout_corrections").fetchone()[0]
            == count
        )


def test_compact_previous_performance_from_older_sqlite_row(tmp_path):
    """A weight-only SQLite snapshot gains native sets only during migration."""
    from workout_tracker.workouts import latest_measurement

    root = tmp_path / "old-weight"
    person, _, routine, _, _ = legacy(root)
    with database_session(root, write=True) as db:
        from test_history import manual
        identity, _ = manual(db, person, routine, "2020-10-01", weight_0="40.9",
                             reps_0_0="12", reps_0_1="10", reps_0_2="0")
    migrate_storage(root, 16)
    with database_session(root) as db:
        row = source_history.effective(db, person, identity)[1][0]
        assert latest_measurement(row) == "40.9 lbs - Reps: 12-10-0"
        assert latest_measurement(dict(row, capabilities=1)) == "40.9 lbs"
