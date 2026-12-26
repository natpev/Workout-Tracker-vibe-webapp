# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Read and verify pre-16 source records on an isolated upgrade connection.

The archived formats encoded measurements in several places. Preserve the
released correction validation and compare effective values before projecting
a native candidate. Never call this reader to interpret native results.
"""

from datetime import datetime
from zoneinfo import ZoneInfo
import json

from . import catalog as c, workouts as w
from .history import chronology, json_text, parse_date
from .storage import StorageError


def schema4(db):
    """Require explicit schema 4 without automatically upgrading existing storage."""
    if db.execute('PRAGMA user_version').fetchone()[0] < 4:
        raise StorageError('History requires an explicit target-4 migration.')


def live_entries(db, person_id, session_id):
    """Decode original results for either a resumable draft or a closed session."""
    parent = w.session(db, person_id, session_id)
    rows = db.execute(
        "SELECT * FROM workout_entries WHERE session_id=? AND person_id=? ORDER BY position",
        (session_id, person_id),
    ).fetchall()
    if len(rows) != parent["entry_count"] or [r["position"] for r in rows] != list(
        range(len(rows))
    ):
        raise StorageError("Workout snapshot consistency verification failed.")
    from .repetitions import decode

    result = [decode(row, partial=parent["status"] != "completed") for row in rows]
    if (
        db.execute("PRAGMA user_version").fetchone()[0] >= 11
        and parent["status"] == "draft"
    ):
        for row in result:
            if row["measurement_type"] == "weight" and row.get("actual_reps") is None:
                row["actual_reps"] = [None] * row["target_sets"]
    from .archive_measurements import read

    return [read(db, row) for row in result]


def original(db, person_id, identity):
    """Identify the immutable source in its original namespace."""
    schema4(db)
    c.person(db, person_id, archived=True)
    parent = db.execute(
        "SELECT * FROM workout_sessions WHERE id=? AND person_id=? AND status='completed'",
        (identity, person_id),
    ).fetchone()
    if parent:
        parent = dict(parent)
        local = datetime.fromisoformat(parent["started_at"]).astimezone(
            ZoneInfo(parent["timezone"])
        )
        parent.update(
            source="live",
            workout_time=local.strftime("%H:%M:%S"),
            occurred_at=parent["started_at"],
            entered_at=parent["finished_at"],
        )
        rows = [dict(row) for row in live_entries(db, person_id, identity)]
    else:
        found = db.execute(
            "SELECT * FROM historical_workouts WHERE id=? AND person_id=?",
            (identity, person_id),
        ).fetchone()
        if not found:
            raise c.MissingRecord("Completed workout not found for this person.")
        parent = dict(found)
        parent.update(
            source="historical",
            status="completed",
            finished_at=parent["entered_at"],
            started_at=parent["occurred_at"],
        )
        rows = [
            dict(row)
            for row in db.execute(
                "SELECT * FROM historical_entries WHERE session_id=? AND person_id=? ORDER BY position",
                (identity, person_id),
            )
        ]
        if len(rows) != parent["entry_count"] or [r["position"] for r in rows] != list(
            range(len(rows))
        ):
            raise StorageError("Historical snapshot consistency failed.")
        # live_entries already decodes live repetitions and loads live set rows.
        from .repetitions import decode
        from .archive_measurements import read

        rows = [read(db, decode(row), "historical") for row in rows]
    parent["routine_deleted"] = (
        db.execute(
            "SELECT 1 FROM routines WHERE id=? AND person_id=?",
            (parent["routine_id"], person_id),
        ).fetchone()
        is None
    )
    return parent, rows


def value_state(parent, rows):
    """Capture only correctable occurrence/measurement fields, not snapshot metadata."""
    return dict(
        workout_date=parent["workout_date"],
        workout_time=parent["workout_time"],
        occurred_at=parent["occurred_at"],
        entries=[
            {
                **{
                    key: row[key]
                    for key in (
                        "id",
                        "actual_weight_tenths_lb",
                        "actual_duration_seconds",
                        "increase_next_time",
                    )
                },
                **({"normalized": row["normalized"]} if "normalized" in row else {}),
                **(
                    {"sets": row["sets"]}
                    if row.get("capabilities") is not None
                    else {"actual_reps": row["actual_reps"]}
                    if row.get("actual_reps") is not None
                    else {}
                ),
            }
            for row in rows
        ],
    )


def validate_state(parent, rows, values, *, allow_normalized=False):
    """Reject malformed audit payloads before chart/history readers use any values.

    Snapshot IDs and fields are fixed. Only bounded integer actual values and
    consistent local date/optional aware time may pass the effective-value layer.
    """
    if set(values) != {"workout_date", "workout_time", "occurred_at", "entries"} or [
        r["id"] for r in values["entries"]
    ] != [r["id"] for r in rows]:
        raise ValueError("Correction shape mismatch")
    parse_date(values["workout_date"])
    clock, instant = values["workout_time"], values["occurred_at"]
    if (clock is None) != (instant is None):
        raise ValueError("Correction date/time mismatch")
    if instant is not None:
        parsed = datetime.fromisoformat(instant)
        if parsed.tzinfo is None:
            raise ValueError("Correction time is not aware")
        local = parsed.astimezone(ZoneInfo(parent["timezone"]))
        if (
            local.date().isoformat() != values["workout_date"]
            or local.strftime("%H:%M:%S") != clock
        ):
            raise ValueError("Correction date/time mismatch")
    for row, value in zip(rows, values["entries"]):
        if "normalized" in value:
            if not allow_normalized or row.get("capabilities") is not None:
                raise ValueError("Unsupported normalized correction")
            raw = {key: item for key, item in value.items() if key != "normalized"}
            expected = {
                "id",
                "actual_weight_tenths_lb",
                "actual_duration_seconds",
                "increase_next_time",
            }
            if set(raw) not in (expected, expected | {"actual_reps"}):
                raise ValueError("Invalid converted correction fields")
            for field, minimum in (
                ("actual_weight_tenths_lb", 0),
                ("actual_duration_seconds", 1),
            ):
                item = raw[field]
                if item is not None and (
                    type(item) is not int or not minimum <= item <= w.MAX_INTEGER
                ):
                    raise ValueError("Invalid converted scalar")
            if (
                row["measurement_type"] == "weight"
                and raw["actual_duration_seconds"] is not None
            ):
                raise ValueError("Unexpected duration")
            if (
                row["measurement_type"] == "time"
                and raw["actual_weight_tenths_lb"] is not None
            ):
                raise ValueError("Unexpected weight")
            from .repetitions import validate as validate_reps

            validate_reps(row, raw.get("actual_reps"))
            from .normalized_history import validate_extension

            validate_extension(dict(row, **raw), value["normalized"])
            performed = any(
                s["status"] == "completed" for s in value["normalized"]["sets"]
            )
            flag = raw["increase_next_time"]
            if performed and (type(flag) is not int or flag not in (0, 1)):
                raise ValueError("Invalid converted increase flag")
            if not performed and (
                flag is not None
                or raw["actual_weight_tenths_lb"] is not None
                or raw["actual_duration_seconds"] is not None
            ):
                raise ValueError("Skipped converted exercise must retain NULLs")
            continue
        if row.get("capabilities") is not None:
            from .measurements import validate

            expected = {
                "id",
                "actual_weight_tenths_lb",
                "actual_duration_seconds",
                "increase_next_time",
                "sets",
            }
            if set(value) != expected or value["actual_duration_seconds"] is not None:
                raise ValueError("Invalid unified correction shape")
            validate(
                row, value["actual_weight_tenths_lb"], value["sets"], complete=True
            )
            performed = any(r["status"] == "completed" for r in value["sets"])
            flag = value["increase_next_time"]
            if performed and (type(flag) is not int or flag not in (0, 1)):
                raise ValueError("Invalid increase flag")
            if not performed and (
                flag is not None or value["actual_weight_tenths_lb"] is not None
            ):
                raise ValueError("Skipped exercise must retain NULLs")
            continue
        if set(value) not in (
            {
                "id",
                "actual_weight_tenths_lb",
                "actual_duration_seconds",
                "increase_next_time",
            },
            {
                "id",
                "actual_weight_tenths_lb",
                "actual_duration_seconds",
                "increase_next_time",
                "actual_reps",
            },
        ):
            raise ValueError("Correction fields mismatch")
        from .repetitions import validate as validate_reps

        actual = validate_reps(row, value.get("actual_reps"))
        if (
            row.get("reps_required", 0)
            and value["actual_weight_tenths_lb"] is not None
            and actual is None
        ):
            raise ValueError("Actual repetitions are required for this completed entry")
        if value["actual_weight_tenths_lb"] is None and actual is not None:
            raise ValueError("Skipped actual repetitions must be NULL")
        weight, duration, flag = (
            value[key]
            for key in (
                "actual_weight_tenths_lb",
                "actual_duration_seconds",
                "increase_next_time",
            )
        )
        if weight is not None and (
            type(weight) is not int or not 0 <= weight <= w.MAX_INTEGER
        ):
            raise ValueError("Invalid audit weight")
        if duration is not None and (
            type(duration) is not int or not 1 <= duration <= w.MAX_INTEGER
        ):
            raise ValueError("Invalid audit duration")
        if (
            row["measurement_type"] == "weight"
            and duration is not None
            or row["measurement_type"] == "time"
            and weight is not None
        ):
            raise ValueError("Incompatible audit measurement")
        if row["measurement_type"] == "weight_duration" and (weight is None) != (
            duration is None
        ):
            raise ValueError(
                "Combined audit measurements must both be present or both NULL"
            )
        if weight is None and duration is None:
            if flag is not None:
                raise ValueError("Skipped audit flag")
        elif type(flag) is not int or flag not in (0, 1):
            raise ValueError("Invalid audit flag")


def raw_effective(db, person_id, identity):
    """Overlay latest appended values; original records and immutable fields stay intact."""
    parent, rows = original(db, person_id, identity)
    latest = db.execute(
        "SELECT * FROM workout_corrections WHERE workout_id=? AND person_id=? ORDER BY revision DESC LIMIT 1",
        (identity, person_id),
    ).fetchone()
    parent["correction_revision"] = 0
    if latest:
        try:
            values = json.loads(latest["after_json"])
            validate_state(
                parent,
                rows,
                values,
                allow_normalized=db.execute("PRAGMA user_version").fetchone()[0] >= 15,
            )
            for row, measurement in zip(rows, values["entries"]):
                row.update(measurement)
                if "actual_reps_json" in row:
                    row["actual_reps"] = measurement.get("actual_reps")
            parent.update(
                {
                    key: values[key]
                    for key in ("workout_date", "workout_time", "occurred_at")
                }
            )
            parent["correction_revision"] = latest["revision"]
        except (ValueError, TypeError, KeyError) as error:
            raise StorageError("Correction audit validation failed.") from error
    from .basis import overlay

    overlay(db, person_id, identity, rows)
    return parent, rows


def effective(db, person_id, identity, *, normalized_rows=None):
    """Use the stored sidecar only for checking the schema-15 projection."""
    parent, rows = raw_effective(db, person_id, identity)
    if db.execute("PRAGMA user_version").fetchone()[0] == 15:
        from .normalized_history import apply

        apply(db, parent, rows, normalized_rows)
    return parent, rows


def audit(db, person_id, identity):
    """Read immutable before/after values, ordered by correction sequence."""
    parent, _ = original(db, person_id, identity)
    result = [
        dict(
            row,
            before=json.loads(row["before_json"]),
            after=json.loads(row["after_json"]),
        )
        for row in db.execute(
            "SELECT * FROM workout_corrections WHERE person_id=? AND workout_id=? ORDER BY revision",
            (person_id, identity),
        )
    ]
    from .basis import enabled

    if enabled(db):
        for row in result:
            transitions = [
                dict(r)
                for r in db.execute(
                    "SELECT a.before_basis,a.after_basis,t.created_at FROM basis_assignments a JOIN basis_transitions t ON t.id=a.transition_id WHERE a.correction_id=?",
                    (row["id"],),
                )
            ]
            if transitions:
                row["basis_transitions"] = transitions
    return result


def all_completed(db, person_id, *, normalized=True):
    """Unify completed native/manual sources; discarded and active drafts are excluded."""
    schema4(db)
    c.person(db, person_id, archived=True)
    identities = [
        row[0]
        for row in db.execute(
            "SELECT id FROM workout_sessions WHERE person_id=? AND status='completed' UNION ALL SELECT id FROM historical_workouts WHERE person_id=?",
            (person_id, person_id),
        )
    ]
    saved = None
    if normalized and db.execute("PRAGMA user_version").fetchone()[0] == 15:
        saved = {}
        for source in ("live", "historical"):
            for result in db.execute(
                f"SELECT * FROM normalized_{source}_entries WHERE person_id=?",
                (person_id,),
            ):
                saved.setdefault(result["workout_id"], {})[result["entry_id"]] = result
    return sorted(
        [
            effective(
                db,
                person_id,
                identity,
                normalized_rows=saved.get(identity, {}) if saved is not None else None,
            )
            if normalized
            else raw_effective(db, person_id, identity)
            for identity in identities
        ],
        key=lambda pair: chronology(pair[0]),
        reverse=True,
    )


def validate_chain(db, person_id, identity):
    """Check one immutable snapshot through every revision before extending it."""
    parent, rows = original(db, person_id, identity)
    try:
        current = value_state(parent, rows)
        validate_state(parent, rows, current)
        for index, change in enumerate(audit(db, person_id, identity), 1):
            if change["revision"] != index or change["before"] != current:
                raise StorageError("Correction audit chain verification failed.")
            validate_state(
                parent,
                rows,
                change["after"],
                allow_normalized=db.execute("PRAGMA user_version").fetchone()[0] >= 15,
            )
            if db.execute("PRAGMA user_version").fetchone()[0] == 15:
                from .normalized_history import verify_transition

                verify_transition(rows, current, change["after"])
            current = change["after"]
    except (ValueError, TypeError, LookupError, OverflowError, RecursionError) as error:
        raise StorageError("Correction audit validation failed.") from error
