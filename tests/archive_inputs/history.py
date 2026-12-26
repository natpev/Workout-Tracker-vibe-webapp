# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Historical submission and correction fixtures for schemas 4 through 15."""

import json
from uuid import uuid4

from workout_tracker import archive_history as source, history as live
from workout_tracker import catalog as c, workouts as w
from workout_tracker.history import occurrence, json_text
from . import fixture_writer
from .workouts import measurement


original = fixture_writer(live.original)(source.original)
effective = fixture_writer(live.effective)(source.effective)
audit = fixture_writer(live.audit)(source.audit)
all_completed = fixture_writer(live.all_completed)(source.all_completed)
validate_chain = fixture_writer(live.validate_chain)(source.validate_chain)


def listing(db, person, values):
    return live.listing(db, person, values, completed=all_completed(db, person))


@fixture_writer(live.prepare)
def prepare(db, person_id, routine_id, values, zone):
    """Append a fixed routine snapshot for historical review, without creating a draft."""
    source.schema4(db)
    routine = c.routine(db, person_id, routine_id)
    day, clock, stamp = occurrence(
        w.field(values, "workout_date"),
        w.field(values, "workout_time"),
        zone,
        w.field(values, "fold"),
    )
    rows = [
        dict(row)
        for row in db.execute(
            "SELECT re.*,e.name FROM routine_exercises re JOIN exercises e ON e.id=re.exercise_id WHERE re.routine_id=? ORDER BY re.position",
            (routine_id,),
        )
    ]
    if not rows:
        raise c.ValidationError("Choose a routine with at least one exercise.")
    if db.execute("PRAGMA user_version").fetchone()[0] >= 13:
        from workout_tracker.measurements import mask, configuration

        for row in rows:
            row["capabilities"] = mask(row)
            row.update(
                zip(
                    (
                        "measurement_type",
                        "target_sets",
                        "target_reps",
                        "target_duration_seconds",
                        "unit",
                        "weight_meaning",
                        "notes",
                    ),
                    configuration(c.default_values(row)),
                )
            )
    for row in rows:
        if row["measurement_type"] == "time" and "weight_basis" in row:
            row["weight_basis"] = "not_configured"
    identity = uuid4().hex
    db.execute(
        "INSERT INTO historical_forms VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            identity,
            person_id,
            routine_id,
            routine["name"],
            zone,
            day,
            clock,
            stamp,
            w.now().isoformat(),
            json_text(rows),
        ),
    )
    return identity


@fixture_writer(live.prepared)
def prepared(db, person_id, form_id):
    """Read an owned immutable preparation, independent of subsequent routine editing."""
    source.schema4(db)
    c.person(db, person_id, archived=True)
    row = db.execute(
        "SELECT * FROM historical_forms WHERE id=? AND person_id=?",
        (form_id, person_id),
    ).fetchone()
    if row is None:
        raise c.MissingRecord("Historical form not found for this person.")
    return dict(row), json.loads(row["snapshots_json"])


def measurement_fields(row, values, index):
    """Map indexed historical form names to the live parser's per-set field names."""
    result = {
        key: values.get(f"{key}_{index}", "")
        for key in ("weight", "minutes", "seconds", "increase")
    }
    for set_index in range(row["target_sets"]):
        for field in ("reps", "minutes", "seconds", "status"):
            result[f"{field}_{set_index}"] = values.get(
                f"{field}_{index}_{set_index}", ""
            )
    return result


def entered_measurements(rows, values, modern=False):
    """Validate every typed row before any completion/correction SQL is issued."""
    results = []
    for index, row in enumerate(rows):
        fields = measurement_fields(row, values, index)
        if row.get("capabilities") is not None:
            from workout_tracker.measurements import parse

            result = parse(row, fields, complete=True)
            if "measurement_type" in row:
                result["actual_duration_seconds"] = None
            results.append(dict(result, id=row["id"]))
            continue
        weight, duration, flag = measurement(row, fields)
        result = dict(
            id=row["id"],
            actual_weight_tenths_lb=weight,
            actual_duration_seconds=duration,
            increase_next_time=flag,
        )
        if modern and row["measurement_type"] == "weight" and weight is not None:
            from workout_tracker.repetitions import inputs

            actual = inputs(
                row,
                fields,
                legacy="actual_reps_json" in row
                and row.get("actual_reps") is None
                and not row.get("reps_required", 0),
            )
            if actual is not None:
                result["actual_reps"] = actual
        results.append(result)
    if (
        not any(
            any(s["status"] == "completed" for s in row["sets"])
            if "sets" in row
            else row["actual_weight_tenths_lb"] is not None
            or row["actual_duration_seconds"] is not None
            for row in results
        )
        and values.get("confirm_all_skipped") != "yes"
    ):
        raise w.AllSkipped("Confirm saving an entirely skipped workout.")
    return results


@fixture_writer(live.complete_historical)
def complete_historical(db, person_id, form_id, values):
    """Create a complete historical session/entries atomically; retries reuse its ID.

    These tables do not use the one-active-draft index. The routine and original
    workout tables are never changed. The caller commits everything or nothing.
    """
    form, rows = prepared(db, person_id, form_id)
    existing = db.execute(
        "SELECT id FROM historical_workouts WHERE form_id=? AND person_id=?",
        (form_id, person_id),
    ).fetchone()
    if existing:
        return existing[0]
    from workout_tracker.basis import enabled

    modern = enabled(db)
    if modern and any(
        (
            row["capabilities"] & 1
            if row.get("capabilities") is not None
            else row["measurement_type"] != "time"
        )
        and row.get("weight_basis", "not_configured") == "not_configured"
        for row in rows
    ):
        raise c.ValidationError(
            "This old historical review lacks Weight Basis. Prepare a new review before saving."
        )
    measurements = entered_measurements(
        rows, values, db.execute("PRAGMA user_version").fetchone()[0] >= 10
    )
    identity = uuid4().hex
    db.execute(
        "INSERT INTO historical_workouts VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            identity,
            person_id,
            form["routine_id"],
            form["routine_name"],
            form["timezone"],
            form["workout_date"],
            form["workout_time"],
            form["occurred_at"],
            w.now().isoformat(),
            form_id,
            len(rows),
        ),
    )
    for position, (row, result) in enumerate(zip(rows, measurements)):
        columns = "id,session_id,person_id,exercise_id,name,position,measurement_type,target_sets,target_reps,target_duration_seconds,unit,weight_meaning,notes,actual_weight_tenths_lb,actual_duration_seconds,increase_next_time"
        stored = (
            uuid4().hex,
            identity,
            person_id,
            row["exercise_id"],
            row["name"],
            position,
            row["measurement_type"],
            row["target_sets"],
            row["target_reps"],
            row["target_duration_seconds"],
            row["unit"],
            row["weight_meaning"],
            row["notes"],
            result["actual_weight_tenths_lb"],
            result["actual_duration_seconds"],
            result["increase_next_time"],
        )
        if modern:
            columns += ",weight_basis"
            stored += (row.get("weight_basis", "not_configured"),)
        if db.execute("PRAGMA user_version").fetchone()[0] >= 10:
            from workout_tracker.repetitions import encode

            columns += ",actual_reps_json"
            stored += (encode(result.get("actual_reps")),)
        if db.execute("PRAGMA user_version").fetchone()[0] >= 11:
            columns += ",reps_required"
            stored += (int(row["measurement_type"] == "weight"),)
        if row.get("capabilities") is not None:
            columns += ",capabilities"
            stored += (row["capabilities"],)
        db.execute(
            f"INSERT INTO historical_entries({columns}) VALUES ({','.join('?' for _ in stored)})",
            stored,
        )
        if row.get("capabilities") is not None:
            from workout_tracker.measurements import insert_sets

            insert_sets(db, stored[0], result["sets"], "historical")
    if db.execute("PRAGMA user_version").fetchone()[0] == 15:
        from workout_tracker.normalized_history import refresh

        refresh(db, person_id, identity)
    return identity


@fixture_writer(live.correct)
def correct(db, person_id, identity, values):
    """Seed a genuine historical audit before explicit candidate conversion."""
    source.validate_chain(db, person_id, identity)
    parent, rows = source.effective(db, person_id, identity)
    if db.execute("PRAGMA user_version").fetchone()[0] == 15:
        from workout_tracker.normalized_history import verify_before_correction

        verify_before_correction(db, person_id, identity, rows)
    day, clock, stamp = live.corrected_occurrence(parent, values)
    after = dict(
        workout_date=day,
        workout_time=clock,
        occurred_at=stamp,
        entries=entered_measurements(
            rows, values, db.execute("PRAGMA user_version").fetchone()[0] >= 10
        ),
    )
    from workout_tracker.archive_history import raw_effective, value_state

    visible_before = dict(
        workout_date=parent["workout_date"],
        workout_time=parent["workout_time"],
        occurred_at=parent["occurred_at"],
        entries=[
            {key: row[key] for key in result}
            for row, result in zip(rows, after["entries"])
        ],
    )
    if after == visible_before:
        raise c.ValidationError("No corrected values were changed.")
    if db.execute("PRAGMA user_version").fetchone()[0] == 15:
        from workout_tracker.normalized_history import correction

        _, raw_rows = raw_effective(db, person_id, identity)
        after["entries"] = [
            correction(raw, shown, entered)
            if raw.get("capabilities") is None
            else entered
            for raw, shown, entered in zip(raw_rows, rows, after["entries"])
        ]
    latest = db.execute(
        "SELECT after_json FROM workout_corrections WHERE workout_id=? ORDER BY revision DESC LIMIT 1",
        (identity,),
    ).fetchone()
    before = (
        json.loads(latest[0])
        if latest
        else value_state(*raw_effective(db, person_id, identity))
    )
    if after == before:
        raise c.ValidationError("No corrected values were changed.")
    db.execute(
        "INSERT INTO workout_corrections VALUES (?,?,?,?,?,?,?)",
        (
            uuid4().hex,
            identity,
            person_id,
            parent["correction_revision"] + 1,
            w.now().isoformat(),
            json_text(before),
            json_text(after),
        ),
    )
    if db.execute("PRAGMA user_version").fetchone()[0] == 15:
        from workout_tracker.normalized_history import refresh

        refresh(db, person_id, identity)
    return parent["correction_revision"] + 1
