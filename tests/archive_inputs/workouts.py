# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Seed legacy drafts and completed sessions for explicit upgrade tests only."""

from uuid import uuid4
from zoneinfo import ZoneInfo
from workout_tracker import workouts as live, catalog
from workout_tracker.archive_history import live_entries
from workout_tracker.workouts import (
    field,
    weight_tenths,
    duration_seconds,
    MeasurementError,
    RevisionConflict,
    AllSkipped,
    active,
    session,
    revision,
)
from . import fixture_writer

entries = fixture_writer(live.entries)(live_entries)


def measurement(entry, values):
    """Validate retained legacy actuals; new capability results use measurements.py.

    A half-entered pair remains visible in the browser but cannot be committed
    as performed or skipped. No historical/default measurement is substituted.
    """
    kind = entry["measurement_type"]
    errors = {}
    weight = duration = None
    if kind in ("weight", "weight_duration"):
        try:
            weight = weight_tenths(field(values, "weight"))
        except catalog.ValidationError as error:
            errors["weight"] = str(error)
    if kind in ("time", "weight_duration"):
        try:
            duration = duration_seconds(
                field(values, "minutes"), field(values, "seconds")
            )
        except catalog.ValidationError as error:
            errors.update(minutes=str(error), seconds=str(error))
    if kind == "weight_duration" and (weight is None) != (duration is None):
        message = (
            "Enter both weight and a positive duration, or leave both blank to skip."
        )
        if weight is None:
            errors.setdefault("weight", message)
        if duration is None:
            errors.setdefault("minutes", message)
            errors.setdefault("seconds", message)
    flag = field(values, "increase")
    if flag not in ("", "0", "1"):
        errors["increase"] = "Invalid increase recommendation."
    if errors:
        raise MeasurementError(errors)
    increase = None if weight is None and duration is None else int(flag == "1")
    return weight, duration, increase


@fixture_writer(live.start)
def start(db, person_id, routine_id, zone):
    """Start once, copying every configuration with blank actual measurements.

    A retry or second start while a draft exists returns that same draft for
    explicit resume/discard. No routine edit can later change copied fields.
    """
    catalog.person(db, person_id)
    routine = catalog.routine(db, person_id, routine_id)
    existing = active(db, person_id)
    if existing:
        return existing["id"], False
    rows = db.execute(
        "SELECT re.*,e.name FROM routine_exercises re JOIN exercises e ON e.id=re.exercise_id "
        "WHERE re.routine_id=? ORDER BY re.position",
        (routine_id,),
    ).fetchall()
    if not rows:
        raise catalog.ValidationError(
            "Add at least one exercise before starting this routine."
        )
    stamp = live.now()
    identity = uuid4().hex
    db.execute(
        "INSERT INTO workout_sessions(id,person_id,routine_id,routine_name,timezone,workout_date,"
        "started_at,updated_at,entry_count) VALUES (?,?,?,?,?,?,?,?,?)",
        (
            identity,
            person_id,
            routine_id,
            routine["name"],
            zone,
            stamp.astimezone(ZoneInfo(zone)).date().isoformat(),
            stamp.isoformat(),
            stamp.isoformat(),
            len(rows),
        ),
    )
    modern = db.execute("PRAGMA user_version").fetchone()[0] >= 9
    for position, row in enumerate(rows):
        unified = db.execute("PRAGMA user_version").fetchone()[0] >= 13
        if unified:
            from .catalog import mask, configuration

            row = dict(row)
            row["capabilities"] = mask(row)
            configured = configuration(catalog.default_values(row))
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
                    configured,
                )
            )
        columns = "id,session_id,person_id,exercise_id,name,position,measurement_type,target_sets,target_reps,target_duration_seconds,unit,weight_meaning,notes"
        values = (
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
        )
        if modern:
            columns += ",weight_basis"
            values += (
                "not_configured"
                if row["measurement_type"] == "time"
                else row["weight_basis"],
            )
        if (
            db.execute("PRAGMA user_version").fetchone()[0] >= 10
            and row["measurement_type"] == "weight"
        ):
            from workout_tracker.repetitions import encode

            actual = [
                None
                if db.execute("PRAGMA user_version").fetchone()[0] >= 11
                else row["target_reps"]
            ] * row["target_sets"]
            columns += ",actual_reps_json"
            values += (encode(actual),)
        if db.execute("PRAGMA user_version").fetchone()[0] >= 11:
            columns += ",reps_required"
            values += (int(row["measurement_type"] == "weight"),)
        if unified:
            columns += ",capabilities"
            values += (row["capabilities"],)
        db.execute(
            f"INSERT INTO workout_entries({columns}) VALUES ({','.join('?' for _ in values)})",
            values,
        )
        if unified:
            from .catalog import insert_sets

            insert_sets(
                db,
                values[0],
                [
                    dict(
                        status="incomplete",
                        actual_reps=None,
                        actual_duration_seconds=None,
                    )
                    for _ in range(row["target_sets"])
                ],
            )
    return identity, True


@fixture_writer(live.update)
def update(db, person_id, session_id, values, *, completing=False):
    """Persist actuals and a Next-only navigation checkpoint with revision protection."""
    parent = session(db, person_id, session_id)
    if parent["status"] != "draft":
        raise RevisionConflict(
            "This workout is no longer a draft. Reload to view its final state."
        )
    revision(parent, field(values, "revision"))
    rows = entries(db, person_id, session_id)
    entry_id = field(values, "entry_id")
    current = next((row for row in rows if row["id"] == entry_id), None)
    if current is None:
        raise catalog.MissingRecord(
            "Workout exercise not found in this person's snapshot."
        )
    position = catalog.integer(
        field(values, "current_position"), "Exercise position", 0, len(rows) - 1
    )
    action = field(values, "navigation_action")
    if action not in ("", "next", "back", "jump"):
        raise catalog.ValidationError("Choose a valid workout navigation action.")
    if action == "next" and position != current["position"] + 1:
        raise catalog.ValidationError("Next must move to the following exercise.")
    if action == "back" and position != current["position"] - 1:
        raise catalog.ValidationError("Back must move to the previous exercise.")
    # This existing column is the furthest acknowledged Next destination, not
    # a measurement count. Repeated/revisited Next requests cannot count twice.
    checkpoint = (
        max(parent["current_position"], position)
        if action == "next"
        else parent["current_position"]
    )
    if current.get("capabilities") is not None:
        from workout_tracker.measurements import parse

        require = completing or (
            action in ("next", "jump") and position > current["position"]
        )
        result = parse(current, values, complete=require, finalize=completing)
        if (
            current["capabilities"] == 1
            and values.get("automatic_sets") == "yes"
            and db.execute("PRAGMA user_version").fetchone()[0] >= 14
        ):
            for index in range(current["target_sets"]):
                db.execute(
                    "INSERT INTO workout_set_checks VALUES (?,?,?) ON CONFLICT(entry_id,set_index) DO UPDATE SET done=excluded.done",
                    (entry_id, index, int(values.get(f"done_{index}") == "yes")),
                )
        db.execute(
            "UPDATE workout_entries SET actual_weight_tenths_lb=?,increase_next_time=? WHERE id=?",
            (result["actual_weight_tenths_lb"], result["increase_next_time"], entry_id),
        )
        for index, row in enumerate(result["sets"]):
            db.execute(
                "UPDATE workout_sets SET status=?,actual_reps=?,actual_duration_seconds=? WHERE entry_id=? AND set_index=?",
                (
                    row["status"],
                    row["actual_reps"],
                    row["actual_duration_seconds"],
                    entry_id,
                    index,
                ),
            )
        db.execute(
            "UPDATE workout_sessions SET revision=revision+1,current_position=?,updated_at=? WHERE id=? AND person_id=?",
            (checkpoint, live.now().isoformat(), session_id, person_id),
        )
        return session(db, person_id, session_id)
    weight, duration, increase = measurement(current, values)
    db.execute(
        "UPDATE workout_entries SET actual_weight_tenths_lb=?,actual_duration_seconds=?,increase_next_time=? "
        "WHERE id=? AND session_id=? AND person_id=?",
        (weight, duration, increase, entry_id, session_id, person_id),
    )
    if db.execute("PRAGMA user_version").fetchone()[0] >= 10:
        from workout_tracker.repetitions import inputs, encode, RepetitionError

        try:
            partial = db.execute("PRAGMA user_version").fetchone()[0] >= 11
            require = completing or (
                action in ("next", "jump") and position > current["position"]
            )
            actual = (
                inputs(current, values, partial=partial and not require)
                if weight is not None
                else inputs(current, values, partial=True)
                if partial
                else None
            )
        except RepetitionError as error:
            raise MeasurementError({f"reps_{error.index}": str(error)}) from error
        db.execute(
            "UPDATE workout_entries SET actual_reps_json=? WHERE id=?",
            (encode(actual), entry_id),
        )
    db.execute(
        "UPDATE workout_sessions SET revision=revision+1,current_position=?,updated_at=? WHERE id=? AND person_id=?",
        (checkpoint, live.now().isoformat(), session_id, person_id),
    )
    return session(db, person_id, session_id)


def count_performed(rows):
    """Count non-NULL actual values; explicit zero weight counts, navigation does not."""
    total = 0
    for original in rows:
        row = dict(original)
        if "sets" in row:
            total += any(r["status"] == "completed" for r in row["sets"])
        else:
            total += (
                row["actual_weight_tenths_lb"] is not None
                or row["actual_duration_seconds"] is not None
            ) and not (
                isinstance(row.get("actual_reps"), list) and None in row["actual_reps"]
            )
    return total


@fixture_writer(live.finish)
def finish(db, person_id, session_id, values):
    """Atomically persist pending input and complete once, retaining every NULL row.

    Completed retry requests return the existing confirmation without another
    session or write. Stale or invalid pending data roll back as a whole.
    """
    parent = session(db, person_id, session_id)
    if parent["status"] == "completed":
        return parent
    parent = update(db, person_id, session_id, values, completing=True)
    rows = entries(db, person_id, session_id)
    if values.get("automatic_sets") == "yes":
        from workout_tracker.measurements import finalize_draft

        for row in rows:
            if row.get("capabilities") is not None:
                # Schema 13 predates weight-only Done checkboxes.
                has_checks = db.execute("PRAGMA user_version").fetchone()[0] >= 14
                finalize_draft(db, row, checked_sets=None if has_checks else set())
        rows = entries(db, person_id, session_id)
    for row in rows:
        if row.get("capabilities") is not None:
            from workout_tracker.measurements import validate

            validate(row, row["actual_weight_tenths_lb"], row["sets"], complete=True)
    if count_performed(rows) == 0 and values.get("confirm_all_skipped") != "yes":
        raise AllSkipped("Confirm that you want to save an entirely skipped workout.")
    if db.execute("PRAGMA user_version").fetchone()[0] >= 10:
        from workout_tracker.repetitions import encode

        for row in rows:
            if row.get("capabilities") is not None:
                from workout_tracker.measurements import validate

                validate(
                    row, row["actual_weight_tenths_lb"], row["sets"], complete=True
                )
                continue
            actual = row.get("actual_reps")
            if (
                row["measurement_type"] == "weight"
                and row["actual_weight_tenths_lb"] is not None
            ):
                if db.execute("PRAGMA user_version").fetchone()[0] >= 11:
                    if actual is None or None in actual:
                        missing = 1 if actual is None else actual.index(None) + 1
                        raise MeasurementError(
                            {
                                "actual_reps": f"{row['name']}: enter actual repetitions for Set {missing}."
                            }
                        )
                elif actual is None:
                    actual = [row["target_reps"]] * row["target_sets"]
            if row["actual_weight_tenths_lb"] is None:
                actual = None
            db.execute(
                "UPDATE workout_entries SET actual_reps_json=? WHERE id=?",
                (encode(actual), row["id"]),
            )
    stamp = live.now().isoformat()
    db.execute(
        "UPDATE workout_sessions SET status='completed',finished_at=?,updated_at=? WHERE id=? AND person_id=?",
        (stamp, stamp, session_id, person_id),
    )
    if db.execute("PRAGMA user_version").fetchone()[0] >= 15:
        from workout_tracker.normalized_history import refresh

        refresh(db, person_id, session_id)
    return session(db, person_id, session_id)


@fixture_writer(live.discard)
def discard(db, person_id, session_id, values):
    """Discard only an active draft after acknowledgment and a matching revision."""
    parent = session(db, person_id, session_id)
    if parent["status"] != "draft":
        raise RevisionConflict("Only an unfinished workout may be discarded.")
    revision(parent, field(values, "revision"))
    if values.get("confirm") != "yes":
        raise catalog.ValidationError(
            "Acknowledge the discard warning before choosing OK."
        )
    stamp = live.now().isoformat()
    db.execute(
        "UPDATE workout_sessions SET status='discarded',discarded_at=?,updated_at=?,revision=revision+1 "
        "WHERE id=? AND person_id=?",
        (stamp, stamp, session_id, person_id),
    )
