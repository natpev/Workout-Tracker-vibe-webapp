# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Exercise real released storage and activation on disposable databases."""

from archive_inputs import catalog as source_catalog
from archive_inputs import workouts as source_workouts
from archive_inputs import history as source_history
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
            source_catalog.add_entry(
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
            form = source_history.prepare(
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
                expected.add(
                    source_history.complete_historical(db, person, form, values)
                )
        draft, _ = source_workouts.start(db, person, routine, "UTC")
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
        # History must page by effective dates without an audit replay, source
        # table lookup or a separate SELECT for every displayed exercise.
        statements = []
        db.set_trace_callback(statements.append)
        try:
            first, more = history.page(db, person, {}, 1)
            second, end = history.page(db, person, {}, 2)
        finally:
            db.set_trace_callback(None)
        assert more and not end
        assert first + second == completed
        queries = [sql.lower() for sql in statements if "select " in sql.lower()]
        assert len(queries) == 10  # person, ordering, sessions, entries, sets per page
        assert not any(
            table in sql
            for table in (
                "workout_corrections",
                "migration_evidence",
                "historical_",
                "normalized_",
                "basis_assignments",
                "workout_registry",
            )
            for sql in queries
        )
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


def test_approved_scale_rehearsal(tmp_path):
    """Independent synthetic inventory with old and new rows and a resumable draft."""
    root = tmp_path / "scale"
    initialize_storage(root)
    migrate_storage(root, 9)
    with database_session(root, write=True) as db:
        owner = catalog.create_person(db, "Synthetic")
        ids = []
        for i in range(19):
            ids.append(
                source_catalog.create_definition(
                    db,
                    owner,
                    f"Movement {i}",
                    dict(
                        measurement_type="time" if i == 0 else "weight",
                        weight_basis="total",
                        seconds="45",
                        target_sets="2" if i < 3 else "3",
                        target_reps="15",
                    ),
                )
            )
        routines = []
        for n, indexes in enumerate((range(7), range(1, 8), range(1, 9), range(8, 14))):
            routine = catalog.create_routine(db, owner, f"Group {n}")
            routines.append(routine)
            for i in indexes:
                source_catalog.add_entry(
                    db,
                    owner,
                    routine,
                    dict(exercise_id=ids[i], use_library_defaults="yes"),
                )
        for i in range(32):
            session = source_history.prepare(
                db,
                owner,
                routines[int(i >= 19)],
                dict(workout_date="2020-02-29", workout_time=""),
                "UTC",
            )
            if i >= 30:
                continue
            values = {f"weight_{j}": "40" for j in range(7)}
            if i < 19:
                values.pop("weight_0")
                values["seconds_0"] = "60" if i < 5 else "45"
            if i < 9:
                values.pop("weight_1")
            source_history.complete_historical(db, owner, session, values)
        for i in range(13):
            draft, _ = source_workouts.start(
                db, owner, routines[2 if i < 10 else 1], "UTC"
            )
            source_workouts.discard(db, owner, draft, dict(revision="0", confirm="yes"))
        for routine in (routines[2], routines[2], routines[1]):
            live, _ = source_workouts.start(db, owner, routine, "UTC")
            entries = source_workouts.entries(db, owner, live)
            for i, entry in enumerate(entries):
                save = (
                    source_workouts.finish
                    if i + 1 == len(entries)
                    else source_workouts.update
                )
                save(
                    db,
                    owner,
                    live,
                    dict(
                        revision=str(i),
                        entry_id=entry["id"],
                        current_position=str(i),
                        weight="40",
                    ),
                )
    migrate_storage(root, 15)
    with database_session(root, write=True) as db:
        for i in range(3):
            live, _ = source_workouts.start(db, owner, routines[2], "UTC")
            first = source_workouts.entries(db, owner, live)[0]
            source_workouts.finish(
                db,
                owner,
                live,
                dict(
                    revision="0",
                    entry_id=first["id"],
                    current_position="0",
                    automatic_sets="yes",
                    weight="40",
                    reps_0="0",
                    reps_1="15",
                ),
            )
        draft, _ = source_workouts.start(db, owner, routines[2], "UTC")
        stored = source_workouts.entries(db, owner, draft)
        assert len(stored) == 8 and sum(len(e["sets"]) for e in stored) == 22
        assert db.execute("SELECT count(*) FROM workout_registry").fetchone()[0] == 36
    original = selected(root)
    content = original.read_bytes()
    migrate_storage(root, 16)
    assert original.read_bytes() == content
    cases = report(root)["cases"]
    assert cases["1"]["legacy_completed"] == 233
    assert cases["2"]["recorded_duration_entries"] == 19
    assert cases["3"]["skipped_weight_entries"] == 9
    assert cases["4"] == dict(deleted_sessions=13, deleted_entries=101)
    assert cases["5"] == dict(defaults=19, overrides=28)
    assert cases["6"] == dict(
        submitted_forms=30,
        preserved_snapshots=210,
        deleted_forms=2,
        deleted_snapshots=14,
    )
    assert cases["10"]["retired_results"] == 233
    assert cases["11"] == dict(manual_workouts=30, entries=210)
    assert cases["14"]["repointed_sessions"] == 36
    with database_session(root, write=True) as db:
        completed = source_history.all_completed(db, owner)
        assert len(completed) == 36
        assert (
            sum(
                [s["actual_duration_seconds"] for s in row["sets"]] == [60, 60]
                for _, rows in completed
                for row in rows
            )
            == 5
        )
        assert source_workouts.start(db, owner, routines[2], "UTC") == (draft, False)
        resumed = source_workouts.entries(db, owner, draft)
        assert [[e["id"], e["exercise_id"], e["sets"]] for e in resumed] == [
            [e["id"], e["exercise_id"], e["sets"]] for e in stored
        ]
        assert all(
            s["status"] == "incomplete" and s["actual_reps"] is None
            for r in resumed
            for s in r["sets"]
        )
        source_workouts.finish(
            db,
            owner,
            draft,
            dict(
                revision="0",
                entry_id=resumed[0]["id"],
                current_position="0",
                automatic_sets="yes",
                weight="40",
                reps_0="0",
                reps_1="15",
            ),
        )
        assert len(source_history.all_completed(db, owner)) == 37
    assert inspect_storage(root)["schema_version"] == 16


@pytest.mark.parametrize(
    "fault", ["sets", "evidence", "activation", "ddl", "routine", "lineage", "original"]
)
def test_independent_checks_and_recovery(tmp_path, fault):
    """Catch a wrong plan, missing evidence, an intermediate edit or failed final publication."""
    from workout_tracker import native_conversion, migration_report, migrations

    root = tmp_path / "fault"
    legacy(root)
    migrate_storage(root, 15)
    source = selected(root)
    original = source.read_bytes()
    project = native_conversion.project
    publish = migration_report.publish
    upgrade = migrations._upgrade_candidate

    def bad_plan(db, ledger):
        tables = project(db, ledger)
        if fault == "sets":
            rows = tables["workout_sets"]
            next(s for s in rows if s["actual_reps"] == 0)["actual_reps"] = 12
        if fault == "routine":
            tables["routines"][0]["name"] = "Unexpected edit"
        if fault in ("lineage", "original"):
            # A projector could compute valid checksums for the wrong evidence.
            # Compare against the source, independently of any such checksums.
            from workout_tracker.native_audit import record, inventory

            ledger_rows = tables["migration_evidence"]
            session = next(r for r in ledger_rows if r["kind"] == "session")
            data = json.loads(session["record_json"])
            if fault == "lineage":
                data["origins"] = {}
            else:
                data["entries"][0]["notes"] = "Unexpected edit"
            session.update(record("session", session["source_id"], data))
            manifest = next(r for r in ledger_rows if r["kind"] == "inventory")
            manifest.update(
                record(
                    "inventory",
                    "16",
                    inventory(
                        ledger_rows,
                        tables["basis_transitions"],
                        tables["basis_assignments"],
                    ),
                )
            )
        if fault == "evidence":
            tables["migration_evidence"].pop(0)
        return tables

    def bad_publish(root, token, details, outcome):
        if outcome == "activated":
            raise OSError("sensitive detail")
        return publish(root, token, details, outcome)

    def bad_schema(db, version):
        upgrade(db, version)
        db.execute("CREATE TABLE unauthorized(value)")
        db.commit()

    with (
        patch.object(native_conversion, "project", side_effect=bad_plan),
        patch.object(
            migration_report,
            "publish",
            side_effect=bad_publish if fault == "activation" else publish,
        ),
        patch.object(
            migrations,
            "_upgrade_candidate",
            side_effect=bad_schema if fault == "ddl" else upgrade,
        ),
        pytest.raises(StorageError),
    ):
        migrate_storage(root, 16)
    result = report(root)
    assert result["source_unchanged"] and result["outcome"] == "failed"
    assert result["selection_restored"] == (fault == "activation")
    assert "sensitive detail" not in json.dumps(result)
    assert result["discrepancies"] and result["stage"] in result["discrepancies"][0]
    assert selected(root) == source and source.read_bytes() == original
    assert inspect_storage(root)["schema_version"] == 15
    assert migrate_storage(root, 16)["changed"]


def test_native_evidence_cannot_disappear(tmp_path):
    """A missing, formerly valid ledger row cannot be hidden by checking only remaining hashes."""
    from workout_tracker.deletions import capability

    root = tmp_path / "missing"
    legacy(root)
    migrate_storage(root, 16)
    with database_session(root, write=True) as db, capability(db):
        db.execute("DELETE FROM migration_evidence WHERE kind='session'")
    with pytest.raises(StorageError):
        inspect_storage(root)


def test_migrated_deletion_projects_evidence_and_ego(tmp_path):
    from workout_tracker import deletions, ego_lifts
    from test_phase8_deletion import approval

    root = tmp_path / "delete"
    person, _, _, ids, _ = legacy(root)
    migrate_storage(root, 15)
    with database_session(root, write=True) as db:
        exercise = source_history.effective(db, person, ids[0])[1][0]["exercise_id"]
        from archive_fixtures import archived_lift

        archived_lift(db, person, exercise)
    migrate_storage(root, 16)
    with database_session(root, write=True) as db:
        other = ego_lifts.save(
            db,
            person,
            exercise,
            dict(weight="40", repetitions="3", submission_id=uuid4().hex),
        )
        assert ego_lifts.record(db, person, other)["weight_tenths_lb"] == 400
        assert len(ego_lifts.personal_records(db, person)) == 1
        deletions.delete_exercise(
            db, person, exercise, approval(db, "exercise", exercise, person)
        )
        assert not ego_lifts.history(db, person)
        assert len(source_history.effective(db, person, ids[0])[1]) == 2
        assert not db.execute(
            "SELECT 1 FROM migration_evidence WHERE instr(record_json,?)", (exercise,)
        ).fetchone()
    assert inspect_storage(root)["schema_version"] == 16


def test_overlapping_identifiers_and_partial_draft(tmp_path):
    """The old draft namespace can overlap the registry's manual workout IDs."""
    from uuid import UUID
    from workout_tracker.historical_forms import values_for_rows
    from workout_tracker.presentation import clock

    root = tmp_path / "collision"
    initialize_storage(root)
    migrate_storage(root, 12)
    with database_session(root, write=True) as db:
        person = catalog.create_person(db, "Example")
        routine = catalog.create_routine(db, person, "Plan")
        for i in range(2):
            source_catalog.add_entry(
                db,
                person,
                routine,
                dict(
                    name=f"Move {i}",
                    measurement_type="weight",
                    target_sets="2",
                    target_reps="15",
                    weight_basis="total",
                ),
            )
        form = source_history.prepare(
            db, person, routine, dict(workout_date="2020-01-01", workout_time=""), "UTC"
        )
        old = source_history.complete_historical(
            db, person, form, dict(weight_0="40", reps_0_0="12", reps_0_1="0")
        )
        source = source_history.effective(db, person, old)[1]
        with patch.object(
            source_workouts,
            "uuid4",
            side_effect=[UUID(old), *(UUID(e["id"]) for e in source)],
        ):
            draft, _ = source_workouts.start(db, person, routine, "UTC")
        assert old == draft
        first, last = source_workouts.entries(db, person, draft)
        source_workouts.update(
            db,
            person,
            draft,
            dict(
                entry_id=first["id"],
                revision="0",
                current_position="1",
                navigation_action="next",
                weight="25",
                reps_0="12",
                reps_1="0",
            ),
        )
        source_workouts.update(
            db,
            person,
            draft,
            dict(
                entry_id=last["id"],
                revision="1",
                current_position="1",
                weight="30",
                reps_0="9",
            ),
        )
    migrate_storage(root, 16)
    with database_session(root, write=True) as db:
        [(manual, rows)] = source_history.all_completed(db, person)
        assert manual["id"] != draft and manual["occurred_at"] is None
        assert not {r["id"] for r in rows}.intersection(e["id"] for e in source)
        assert rows[0]["actual_weight_tenths_lb"] == 400
        assert [s["actual_reps"] for s in rows[0]["sets"]] == [12, 0]
        mapped = next(
            m for m in report(root)["mappings"] if m["source"] == "historical"
        )
        assert mapped["old"] == old and mapped["new"] == manual["id"]
        assert mapped["entries"] == {
            e["id"]: r["id"] for e, r in zip(source, rows, strict=True)
        }
        parent = workouts.active(db, person)
        assert (
            parent["id"] == draft
            and parent["revision"] == 2
            and parent["current_position"] == 1
        )
        resumed = source_workouts.entries(db, person, draft)
        assert [r["actual_weight_tenths_lb"] for r in resumed] == [250, 300]
        assert [s["actual_reps"] for r in resumed for s in r["sets"]] == [
            12,
            0,
            9,
            None,
        ]
        assert all(s["status"] == "incomplete" for r in resumed for s in r["sets"])
        values = values_for_rows(manual, rows, True, clock)
        source_history.correct(
            db, person, manual["id"], dict(values, weight_0="42", confirm="yes")
        )
        source_workouts.finish(
            db,
            person,
            draft,
            dict(
                entry_id=last["id"],
                revision="2",
                current_position="1",
                automatic_sets="yes",
                weight="30",
                reps_0="9",
                reps_1="10",
            ),
        )
        assert (
            source_history.effective(db, person, manual["id"])[1][0][
                "actual_weight_tenths_lb"
            ]
            == 420
        )
        assert (
            source_history.effective(db, person, draft)[1][0]["actual_weight_tenths_lb"]
            == 250
        )
    assert inspect_storage(root)["schema_version"] == 16


def test_assignment_and_revision_scale(tmp_path):
    """Independent synthetic scale test, with explicit schema-9 audit images.

    Only this disposable source gets synthetic archived events. Every assigned
    value was halved once, with seven subsequent ordinary corrections.
    """
    from workout_tracker import archive_history, basis
    from test_history import manual, correction_payload

    root = tmp_path / "revisions"
    initialize_storage(root)
    migrate_storage(root, 9)
    with database_session(root, write=True) as db:
        person = catalog.create_person(db, "Example")
        routine = catalog.create_routine(db, person, "Strength")
        config = dict(
            name="Lift",
            measurement_type="weight",
            weight_basis="total",
            target_sets="2",
            target_reps="15",
        )
        item = source_catalog.add_entry(db, person, routine, config)
        exercise = catalog.entry(db, person, routine, item)["exercise_id"]
        ids = [
            manual(db, person, routine, "2020-02-29", weight_0="40")[0]
            for _ in range(225)
        ]
        transition = uuid4().hex
        stamp = workouts.now().isoformat()
        effects = []
        for identity in ids:
            before = archive_history.value_state(
                *archive_history.original(db, person, identity)
            )
            (entry,) = before["entries"]
            assert entry["actual_weight_tenths_lb"] == 400
            after = dict(before, entries=[dict(entry, actual_weight_tenths_lb=200)])
            change = uuid4().hex
            db.execute(
                "INSERT INTO workout_corrections VALUES (?,?,?,?,?,?,?)",
                (
                    change,
                    identity,
                    person,
                    1,
                    stamp,
                    history.json_text(before),
                    history.json_text(after),
                ),
            )
            effects.append(
                dict(
                    workout_id=identity,
                    entry_id=entry["id"],
                    before_basis="total",
                    after_basis="per_side",
                    before_weight=400,
                    after_weight=200,
                    correction_id=change,
                )
            )
        payload = basis.audit_payload(dict(config, weight_basis="per_side"))
        db.execute(
            "INSERT INTO basis_transitions VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                transition,
                person,
                exercise,
                1,
                "not_configured",
                "per_side",
                stamp,
                history.json_text(payload),
                basis.digest(payload),
                history.json_text(effects),
            ),
        )
        db.executemany(
            """INSERT INTO basis_assignments VALUES (
                :event,:workout_id,:person,:exercise,:entry_id,:before_basis,:after_basis,
                :before_weight,:after_weight,:correction_id)""",
            [
                dict(e, event=transition, person=person, exercise=exercise)
                for e in effects
            ],
        )
        for identity in ids[:7]:
            source_history.correct(
                db,
                person,
                identity,
                correction_payload(db, person, identity, weight_0="22.5"),
            )
    migrate_storage(root, 15)
    source = selected(root)
    intact = source.read_bytes()
    migrate_storage(root, 16)
    assert source.read_bytes() == intact
    cases = report(root)["cases"]
    assert cases["7"]["converted_revisions"] == 232
    assert cases["8"]["preserved_assignments"] == 225
    with database_session(root) as db:
        completed = native_history.read(db, person)
        assert len(completed) == 225
        for parent, rows in completed:
            amended = parent["id"] in ids[:7]
            assert parent["correction_revision"] == (2 if amended else 1)
            assert rows[0]["weight_basis"] == "per_side"
            assert rows[0]["actual_weight_tenths_lb"] == (225 if amended else 200)
            assert [s["actual_reps"] for s in rows[0]["sets"]] == [15, 15]
    assert inspect_storage(root)["schema_version"] == 16


@pytest.mark.parametrize("second,expected", [("75", 75), ("35", 35), (None, None)])
def test_partial_duration_correction_preserves_the_other_set(
    tmp_path, second, expected
):
    """Schema 15 suppressed the whole chart preference on a single set edit."""
    from workout_tracker.historical_forms import values_for_rows
    from workout_tracker.presentation import clock

    root = tmp_path / "one-set-edit"
    person, _, _, ids, _ = legacy(root)
    migrate_storage(root, 15)
    with database_session(root, write=True) as db:
        parent, rows = source_history.effective(db, person, ids[0])
        values = values_for_rows(parent, rows, True, clock)
        values.update(confirm="yes", seconds_1_1=second or "")
        if second is None:
            values.update(minutes_1_1="", status_1_1="skipped")
        source_history.correct(db, person, ids[0], values)
        plank = source_history.effective(db, person, ids[0])[1][1]
        assert not plank["prefer_legacy_duration"]
        assert plank["legacy_duration_seconds"] == 60
        assert plank["origins"][0]["actual_duration_seconds"] == "prescription"
        assert plank["sets"][0]["actual_duration_seconds"] == 45
    original = selected(root)
    before = original.read_bytes()
    migrate_storage(root, 16)
    assert original.read_bytes() == before
    with database_session(root) as db:
        entry = source_history.effective(db, person, ids[0])[1][1]
        assert entry["target_duration_seconds"] == 45
        assert [s["actual_duration_seconds"] for s in entry["sets"]] == [60, expected]
        assert entry["sets"][1]["status"] == (
            "skipped" if second is None else "completed"
        )
        (revision,) = source_history.audit(db, person, ids[0])
        for stage, durations in (("before", [60, 60]), ("after", [60, expected])):
            sets = revision[stage]["entries"][1]["sets"]
            assert [s["actual_duration_seconds"] for s in sets] == durations
        charts = history.chart_series(db, person, {"exercise": entry["exercise_id"]})
        assert charts[0]["points"][0]["raw"] == max(60, expected or 0)
    assert inspect_storage(root)["schema_version"] == 16


def test_source_repetition_modes_and_retired_prompt(tmp_path):
    """Use two source writers and an acknowledged prompt with a separate reading.

    Match the reviewed column populations independently of the scale fixture.
    The two modes have identical results but different draft requirements.
    """
    from workout_tracker import body_weight

    root = tmp_path / "rep-modes"
    initialize_storage(root)
    migrate_storage(root, 10)
    with database_session(root, write=True) as db:
        owner = catalog.create_person(db, "Example")
        routine = catalog.create_routine(db, owner, "Single movement")
        bases = {}
        for index in range(22):
            basis = "per_side" if index % 2 else "total"
            exercise = source_catalog.create_definition(
                db,
                owner,
                f"Movement {index}",
                dict(
                    measurement_type="weight",
                    target_sets="3",
                    target_reps="15",
                    weight_basis=basis,
                ),
            )
            bases[exercise] = basis
        source_catalog.add_entry(
            db, owner, routine, dict(exercise_id=exercise, use_library_defaults="yes")
        )

    sessions = set()
    for version, count in ((10, 28), (11, 26)):
        migrate_storage(root, version)
        with database_session(root, write=True) as db:
            for _ in range(count):
                session, _ = source_workouts.start(db, owner, routine, "UTC")
                sessions.add(session)
                (row,) = source_workouts.entries(db, owner, session)
                source_workouts.finish(
                    db,
                    owner,
                    session,
                    dict(
                        entry_id=row["id"],
                        revision="0",
                        current_position="0",
                        weight="22.5",
                        reps_0="12",
                        reps_1="10",
                        reps_2="0",
                    ),
                )
    migrate_storage(root, 15)
    with database_session(root, write=True) as db:
        assert tuple(
            db.execute(
                "SELECT count(actual_reps_json),sum(reps_required) FROM workout_entries"
            ).fetchone()
        ) == (54, 26)
        db.execute(
            "INSERT INTO workout_weighin_prompts VALUES (?,?)",
            (session, workouts.now().isoformat()),
        )
        body_weight.manual(
            db, owner, dict(date="2020-01-01", time="08:30", weight="151.125"), "UTC"
        )
        before = {
            table: list(map(tuple, db.execute(f"SELECT * FROM {table}")))
            for table in ("body_weights", "body_weight_audit")
        }
    original = selected(root)
    content = original.read_bytes()
    migrate_storage(root, 16)
    assert original.read_bytes() == content
    cases = report(root)["cases"]
    assert cases["18"]["permanent_assignments"] == 22
    assert cases["21"] == dict(retired_prompts=1, body_weights=1)
    assert cases["1"]["entries_with_inferred_reps"] == 0
    with database_session(root) as db:
        assert (
            dict(db.execute("SELECT exercise_id,weight_basis FROM exercise_defaults"))
            == bases
        )
        for table, expected in before.items():
            assert list(map(tuple, db.execute(f"SELECT * FROM {table}"))) == expected
        completed = native_history.read(db, owner)
        assert len(completed) == 54
        assert {parent["id"] for parent, _ in completed} == sessions
        for _, (entry,) in completed:
            assert entry["target_reps"] == 15 and entry["weight_basis"] == "per_side"
            assert entry["actual_weight_tenths_lb"] == 225
            assert [item["actual_reps"] for item in entry["sets"]] == [12, 10, 0]
