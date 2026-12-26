# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Read and verify pre-16 measurement configurations in archived databases."""

from . import catalog as c
from .catalog import integer, ValidationError
from .measurements import validate, targets

LEGACY = {"weight": 3, "time": 4, "weight_duration": 5}


def configure(values):
    """Convert browser targets to one valid typed configuration, never measurements.

    Only fields for the selected mode are retained. Minute/second inputs become
    a single integer second target, never multiplied by sets. A target must be
    positive; limits bound mistakes without choosing future actual-result rules.
    """
    if values.get("measurement_type") == "flex":
        return configuration(values)
    kind = values.get("measurement_type", "")
    sets = integer(values.get("target_sets", ""), "Sets", 1, 1000)
    notes = str(values.get("notes", "")).strip()
    if len(notes) > 2000:
        raise ValidationError("Notes must contain at most 2000 characters.")
    if kind not in ("weight", "time", "weight_duration"):
        raise ValidationError("Choose Weight, Time or Weight + Duration.")
    has_weight = kind in ("weight", "weight_duration")
    meaning = str(values.get("weight_meaning", "")).strip() if has_weight else ""
    if has_weight and values.get("unit", "lb") != "lb":
        raise ValidationError("Weight unit must be pounds (lb).")
    if len(meaning) > 200:
        raise ValidationError("Weight meaning must contain at most 200 characters.")
    if kind == "weight":
        reps = integer(values.get("target_reps", ""), "Target reps", 1, 10000)
        return kind, sets, reps, None, "lb", meaning, notes
    from .durations import parse_duration

    try:
        duration = parse_duration(
            values.get("minutes", ""), values.get("seconds", ""), 359999
        )
    except ValueError as error:
        raise ValidationError(str(error)) from error
    if duration is None:
        raise ValidationError("Specify a positive target duration.")
    return kind, sets, None, duration, "lb" if has_weight else None, meaning, notes


def configuration(values):
    row = targets(values)
    meaning = (
        str(values.get("weight_meaning", "")).strip() if row["capabilities"] & 1 else ""
    )
    if len(meaning) > 200:
        raise c.ValidationError("Weight meaning must contain at most 200 characters.")
    return (
        "flex",
        row["target_sets"],
        row["target_reps"],
        row["target_duration_seconds"],
        row["unit"],
        meaning,
        row["notes"],
    )


def read(db, entry, source="live"):
    """Load immutable or draft SQL set rows; legacy values are deliberately not expanded."""
    row = dict(entry)
    if row.get("capabilities") is None:
        return row
    table = "workout_sets" if source == "live" else "historical_sets"
    row["sets"] = [
        dict(
            status=r["status"],
            actual_reps=r["actual_reps"],
            actual_duration_seconds=r["actual_duration_seconds"],
        )
        for r in db.execute(
            f"SELECT * FROM {table} WHERE entry_id=? ORDER BY set_index", (row["id"],)
        )
    ]
    return row


def validate_storage(db):
    """Read-only invariants shared by startup, candidate verification and backup/restore."""
    from .storage import StorageError

    try:
        for table in ("exercise_defaults", "routine_exercises"):
            for row in db.execute(f"SELECT * FROM {table}"):
                if row["capabilities"] is None:
                    raise ValueError("Missing current capabilities")
                if row["measurement_type"] != "flex":
                    if row["capabilities"] != LEGACY.get(row["measurement_type"]):
                        raise ValueError("Legacy configuration mismatch")
                else:
                    configured = configuration(c.default_values(row))
                    if configured != tuple(
                        row[k]
                        for k in (
                            "measurement_type",
                            "target_sets",
                            "target_reps",
                            "target_duration_seconds",
                            "unit",
                            "weight_meaning",
                            "notes",
                        )
                    ):
                        raise ValueError("Invalid flex configuration")
        for source, table in (
            ("live", "workout_entries"),
            ("historical", "historical_entries"),
        ):
            for stored in db.execute(
                f"SELECT * FROM {table} WHERE capabilities IS NOT NULL"
            ):
                row = read(db, stored, source)
                complete = (
                    source == "historical"
                    or db.execute(
                        "SELECT status FROM workout_sessions WHERE id=?",
                        (row["session_id"],),
                    ).fetchone()[0]
                    == "completed"
                )
                validate(
                    row, row["actual_weight_tenths_lb"], row["sets"], complete=complete
                )
        from .body_weight import verify_audits

        verify_audits(db)
    except (ValueError, TypeError, KeyError, c.ValidationError) as error:
        raise StorageError(
            "Unified set/body-weight consistency validation failed."
        ) from error
