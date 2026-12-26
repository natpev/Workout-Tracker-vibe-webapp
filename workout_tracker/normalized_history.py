# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Persistent, owner-qualified legacy results and field provenance.

Migration, confirmed corrections and completion of retained legacy drafts derive results.
Ordinary readers fetch one indexed collection per workout. Source snapshots and
old correction payloads remain immutable. Full maintenance recomputes and compares
the representation so neither stale results nor forged provenance pass validation.
"""

import json
from .storage import StorageError
from . import archive_history as h
from .measurements import validate
from .archive_measurements import LEGACY

FIELDS = ("actual_weight_tenths_lb", "actual_duration_seconds", "increase_next_time")


def derive(row):
    """Apply only the approved legacy assumptions, keeping actual overall time."""
    caps = LEGACY[row["measurement_type"]]
    result = dict(
        capabilities=caps,
        measurement_type="flex",
        actual_weight_tenths_lb=row["actual_weight_tenths_lb"],
        actual_duration_seconds=None,
        increase_next_time=row["increase_next_time"],
        legacy_duration_seconds=row["actual_duration_seconds"],
        prefer_legacy_duration=True,
        sets=[],
        origins=[],
    )
    if row.get("normalized") is not None:
        correction = row["normalized"]
        validate_extension(row, correction)
        result.update(correction)
        return result
    performed = (
        row["actual_weight_tenths_lb"] is not None
        or row["actual_duration_seconds"] is not None
    )
    actual = row.get("actual_reps")
    for index in range(row["target_sets"]):
        reps = (
            (actual[index] if actual is not None else row["target_reps"])
            if performed and caps & 2
            else None
        )
        duration = row["target_duration_seconds"] if performed and caps & 4 else None
        result["sets"].append(
            dict(
                status="completed" if performed else "skipped",
                actual_reps=reps,
                actual_duration_seconds=duration,
            )
        )
        result["origins"].append(
            dict(
                status="legacy_performed" if performed else "legacy_unrecorded",
                actual_reps=("recorded" if actual is not None else "prescription")
                if reps is not None
                else "unknown",
                actual_duration_seconds="prescription"
                if duration is not None
                else "unknown",
            )
        )
    # No division or duplication of an original exercise-level duration occurs.
    validate(
        dict(row, capabilities=caps, measurement_type="flex"),
        result["actual_weight_tenths_lb"],
        result["sets"],
        complete=True,
    )
    return result


def validate_extension(row, value):
    """New audit extensions are bounded unified results, never arbitrary JSON."""
    if (
        set(value) != {"sets", "origins", "prefer_legacy_duration"}
        or type(value["prefer_legacy_duration"]) is not bool
    ):
        raise ValueError("Invalid normalized correction")
    validate(
        dict(
            row, capabilities=LEGACY[row["measurement_type"]], measurement_type="flex"
        ),
        row["actual_weight_tenths_lb"],
        value["sets"],
        complete=True,
    )
    if len(value["origins"]) != len(value["sets"]):
        raise ValueError("Invalid provenance length")
    for origin in value["origins"]:
        if set(origin) != {"status", "actual_reps", "actual_duration_seconds"}:
            raise ValueError("Invalid provenance fields")
        if any(
            v
            not in (
                "recorded",
                "prescription",
                "unknown",
                "legacy_performed",
                "legacy_unrecorded",
            )
            for v in origin.values()
        ):
            raise ValueError("Invalid provenance value")


def refresh(db, person, identity):
    """Replace only derived rows in the same locked transaction as their audit."""
    parent, rows = h.raw_effective(db, person, identity)
    table = "normalized_" + parent["source"] + "_entries"
    db.create_function("normalization_in_progress", 0, lambda: 1)
    try:
        db.execute(
            f"DELETE FROM {table} WHERE workout_id=? AND person_id=?",
            (identity, person),
        )
        for row in rows:
            if row.get("capabilities") is None:
                try:
                    converted = derive(row)
                except (
                    ValueError,
                    TypeError,
                    KeyError,
                    RecursionError,
                    OverflowError,
                ) as error:
                    raise StorageError(
                        f"Legacy entry {row['id']} cannot be normalized safely."
                    ) from error
                db.execute(
                    f"INSERT INTO {table} VALUES (?,?,?,?,?)",
                    (
                        row["id"],
                        identity,
                        person,
                        parent["correction_revision"],
                        h.json_text(converted),
                    ),
                )
    finally:
        db.create_function("normalization_in_progress", 0, lambda: 0)


def apply(db, parent, rows, stored=None):
    """Use persisted values and refuse missing, stale or misowned associations."""
    table = "normalized_" + parent["source"] + "_entries"
    if not any(row.get("capabilities") is None for row in rows):
        return
    stored = (
        dict(stored)
        if stored is not None
        else {
            r["entry_id"]: r
            for r in db.execute(
                f"SELECT * FROM {table} WHERE workout_id=? AND person_id=?",
                (parent["id"], parent["person_id"]),
            )
        }
    )
    for row in rows:
        if row.get("capabilities") is not None:
            continue
        result = stored.pop(row["id"], None)
        if result is None or result["revision"] != parent["correction_revision"]:
            raise StorageError("Normalized history is missing or stale.")
        try:
            payload = json.loads(result["result_json"])
            expected = {
                "capabilities",
                "measurement_type",
                *FIELDS,
                "legacy_duration_seconds",
                "prefer_legacy_duration",
                "sets",
                "origins",
            }
            if (
                set(payload) != expected
                or type(payload["capabilities"]) is not int
                or payload["capabilities"] != LEGACY[row["measurement_type"]]
                or payload["measurement_type"] != "flex"
            ):
                raise ValueError("Invalid normalized shape")
            if (
                any(
                    (
                        payload[key] != row[key]
                        or type(payload[key]) is not type(row[key])
                    )
                    for key in ("actual_weight_tenths_lb", "increase_next_time")
                )
                or payload["actual_duration_seconds"] is not None
                or payload["legacy_duration_seconds"] != row["actual_duration_seconds"]
                or type(payload["legacy_duration_seconds"])
                is not type(row["actual_duration_seconds"])
            ):
                raise ValueError("Invalid normalized scalar")
            validate_extension(
                row,
                {
                    key: payload[key]
                    for key in ("sets", "origins", "prefer_legacy_duration")
                },
            )
            row.update(payload)
        except (
            ValueError,
            TypeError,
            KeyError,
            RecursionError,
            OverflowError,
        ) as error:
            raise StorageError("Normalized history cannot be read safely.") from error
    if stored:
        raise StorageError("Normalized history association is invalid.")


def correction(raw, shown, entered):
    """Retain legacy audit fields and append modern measurements with provenance."""
    result = {key: raw[key] for key in FIELDS}
    result["id"] = raw["id"]
    result["actual_weight_tenths_lb"] = entered["actual_weight_tenths_lb"]
    result["increase_next_time"] = entered["increase_next_time"]
    if raw.get("actual_reps") is not None:
        result["actual_reps"] = (
            raw["actual_reps"]
            if result["actual_weight_tenths_lb"] is not None
            else None
        )
    if not any(s["status"] == "completed" for s in entered["sets"]):
        result["actual_duration_seconds"] = None
    origins = []
    changed_duration = False
    for old, new, origin in zip(shown["sets"], entered["sets"], shown["origins"]):
        updated = dict(origin)
        for field in ("status", "actual_reps", "actual_duration_seconds"):
            if old[field] != new[field]:
                updated[field] = "unknown" if new[field] is None else "recorded"
                if field in ("status", "actual_duration_seconds"):
                    changed_duration = True
        origins.append(updated)
    result["normalized"] = dict(
        sets=entered["sets"],
        origins=origins,
        prefer_legacy_duration=shown["prefer_legacy_duration"] and not changed_duration,
    )
    return result


def verify(db):
    """Validate all associations, effective values and provenance without writes."""
    try:
        expected = {"live": {}, "historical": {}}
        for item in db.execute("SELECT id,person_id FROM workout_registry"):
            parent, rows = h.raw_effective(db, item["person_id"], item["id"])
            for row in rows:
                if row.get("capabilities") is None:
                    expected[parent["source"]][row["id"]] = (
                        parent["id"],
                        parent["person_id"],
                        parent["correction_revision"],
                        h.json_text(derive(row)),
                    )
        for source, records in expected.items():
            actual = {
                r["entry_id"]: (
                    r["workout_id"],
                    r["person_id"],
                    r["revision"],
                    r["result_json"],
                )
                for r in db.execute(f"SELECT * FROM normalized_{source}_entries")
            }
            if records != actual:
                raise ValueError(
                    "Normalized history or provenance differs from its source"
                )
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError) as error:
        raise StorageError("Normalized history verification failed.") from error


def verify_transition(rows, before, after):
    """Validate provenance causally against the preceding immutable audit state."""
    for source, old, new in zip(rows, before["entries"], after["entries"]):
        if source.get("capabilities") is not None or "normalized" not in new:
            continue
        raw = dict(source, **old)
        shown = dict(raw, **derive(raw))
        entered = dict(
            id=source["id"],
            **{key: new[key] for key in FIELDS},
            sets=new["normalized"]["sets"],
        )
        expected = correction(raw, shown, entered)
        if expected != new:
            raise ValueError(
                "Normalized correction provenance does not match the changed values"
            )


def verify_before_correction(db, person, identity, shown):
    """Check the affected materialization before it can authorize a new audit.

    Ordinary page reads do not derive results. A correction is a write boundary
    and verifies only this workout against its already-validated source chain.
    """
    _, originals = h.raw_effective(db, person, identity)
    for raw, current in zip(originals, shown):
        if raw.get("capabilities") is None:
            expected = derive(raw)
            if any(current.get(key) != value for key, value in expected.items()):
                raise StorageError(
                    "Normalized history changed unexpectedly. Check storage before correcting."
                )
