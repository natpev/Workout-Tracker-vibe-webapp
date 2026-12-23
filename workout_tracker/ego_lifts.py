# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Separate person-owned strength attempts; never query or write normal workout totals.

Callers own the existing locked transaction. Exact weight tenths and immutable
name/basis snapshots survive edits; corrections/deletions append complete audits.
"""

from datetime import datetime
from fractions import Fraction
from uuid import uuid4
import json
from . import catalog as c, workouts as w, history as h
from .storage import StorageError


def record(db, person, identity):
    """Always qualify lookup by person, including deliberate correction requests."""
    c.person(db, person, archived=True)
    row = db.execute(
        "SELECT * FROM ego_lifts WHERE id=? AND person_id=? AND deleted=0",
        (identity, person),
    ).fetchone()
    if row is None:
        raise c.MissingRecord("Ego Lift not found for this person.")
    return dict(row)


def _attempts(person, exercise):
    """Use the existing person/exercise/time index for a specific selection."""
    clause = "person_id=? AND deleted=0"
    args = [person]
    if exercise:
        clause += " AND exercise_id=?"
        args.append(exercise)
    return clause, args


def history(db, person, exercise="", *, limit=None, offset=0):
    """Read only the requested slice in deterministic newest-first order."""
    c.person(db, person)
    clause, args = _attempts(person, exercise)
    sql = f"SELECT * FROM ego_lifts WHERE {clause} ORDER BY occurred_at DESC,id DESC"
    if limit is not None:
        sql += " LIMIT ? OFFSET ?"
        args.extend((limit, offset))
    return [dict(row) for row in db.execute(sql, args)]


def personal_records(db, person, exercise=""):
    """Keep all-time records independent of pagination, with exact Epley arithmetic.

    Only the heaviest attempt at each eligible rep count can win. Over ten
    reps, only the heaviest matters. Include the latest name even if it is
    not a winning lift. Break ties just as the full history reader does.
    """
    clause, args = _attempts(person, exercise)
    extra = "" if h.canonical(db) else ",weight_meaning"
    return records(
        db.execute(
            f"""
        WITH ranked AS (
            SELECT exercise_id,exercise_name,weight_basis{extra},
                   weight_tenths_lb,repetitions,occurred_at,id,
                   row_number() OVER (
                       PARTITION BY exercise_id,weight_basis{extra},
                                    min(repetitions,11)
                       ORDER BY weight_tenths_lb DESC,repetitions DESC,
                                occurred_at DESC,id DESC
                   ) AS best,
                   row_number() OVER (
                       PARTITION BY exercise_id,weight_basis{extra}
                       ORDER BY occurred_at DESC,id DESC
                   ) AS latest
            FROM ego_lifts WHERE {clause}
        )
        SELECT * FROM ranked WHERE best=1 OR latest=1
        ORDER BY occurred_at DESC,id DESC
    """,
            args,
        )
    )


class MeasurementError(c.ValidationError):
    """Associate service validation with the specific invalid browser input."""

    def __init__(self, field, error):
        super().__init__(str(error))
        self.field = field


def measurements(values):
    """Reuse workout units and preserve the field responsible for an error."""
    try:
        weight = w.weight_tenths(w.field(values, "weight"))
        if weight is None:
            raise c.ValidationError("Enter a weight; explicitly entered zero is valid.")
    except c.ValidationError as error:
        raise MeasurementError("weight", error) from error
    try:
        return weight, c.integer(values.get("repetitions", ""), "Repetitions", 1, 10000)
    except c.ValidationError as error:
        raise MeasurementError("repetitions", error) from error


def audit(db, before, after):
    """Append immutable original/corrected values instead of losing prior attempts."""
    if before is not None:
        _verify_audits(db, before)
    revision = db.execute(
        "SELECT coalesce(max(revision),0)+1 FROM ego_lift_audit WHERE lift_id=?",
        (after["id"],),
    ).fetchone()[0]
    db.execute(
        "INSERT INTO ego_lift_audit VALUES (?,?,?,?,?,?,?)",
        (
            uuid4().hex,
            after["id"],
            after["person_id"],
            revision,
            w.now().isoformat(),
            h.json_text(before) if before else None,
            h.json_text(after),
        ),
    )


def weight_basis(db, exercise):
    """A permanently assigned convention also applies when Weight is currently disabled."""
    from .measurement_rules import assigned
    return assigned(db, exercise) or "total"


def save(db, person, exercise, values):
    """A signed form's unique submission ID makes retries return the original attempt."""
    import re

    c.person(db, person)
    submission = values.get("submission_id", "")
    if not isinstance(submission, str) or not re.fullmatch("[0-9a-f]{32}", submission):
        raise c.ValidationError("Reload the form before saving this lift.")
    old = db.execute(
        "SELECT * FROM ego_lifts WHERE person_id=? AND submission_id=?",
        (person, submission),
    ).fetchone()
    if old:
        if old["exercise_id"] != exercise:
            raise w.RevisionConflict("This form was already used for another exercise.")
        return old["id"]
    definition = c.definition(db, person, exercise)
    defaults = c.exercise_defaults(db, person, exercise)
    weight, reps = measurements(values)
    # A dormant permanent assignment still applies; unweighted/unclassified
    # library definitions use total only for this attempt, without editing defaults.
    basis = weight_basis(db, exercise)
    identity = uuid4().hex
    stamp = w.now().isoformat()
    columns = ["id", "person_id", "exercise_id", "exercise_name", "weight_basis",
               "weight_tenths_lb", "repetitions", "occurred_at", "created_at", "updated_at", "submission_id"]
    if "weight_meaning" in defaults.keys():
        columns.insert(5, "weight_meaning")
    db.execute(
        f"INSERT INTO ego_lifts({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
        (
            identity,
            person,
            exercise,
            definition["name"],
            basis,
            *((defaults["weight_meaning"],) if "weight_meaning" in columns else ()),
            weight,
            reps,
            stamp,
            stamp,
            stamp,
            submission,
        ),
    )
    audit(db, None, record(db, person, identity))
    return identity


def correct(db, person, identity, values):
    """Confirmed revision checks protect newer edits; deletion is audited soft deletion."""
    before = record(db, person, identity)
    if values.get("confirm") != "yes":
        raise c.ValidationError("Confirm this correction or deletion before saving.")
    if values.get("revision") != str(before["revision"]):
        raise w.RevisionConflict("This Ego Lift changed. Reload before editing.")
    deleted = values.get("action") == "delete"
    weight, reps = (
        (before["weight_tenths_lb"], before["repetitions"])
        if deleted
        else measurements(values)
    )
    db.execute(
        "UPDATE ego_lifts SET weight_tenths_lb=?,repetitions=?,deleted=?,updated_at=?,revision=revision+1 WHERE id=? AND person_id=?",
        (weight, reps, int(deleted), w.now().isoformat(), identity, person),
    )
    after = dict(
        db.execute("SELECT * FROM ego_lifts WHERE id=?", (identity,)).fetchone()
    )
    audit(db, before, after)


def records(rows):
    """Compare only compatible exercise/basis/meaning groups; 1RM uses exact Epley fractions."""
    groups = {}
    for row in rows:
        key = (row["exercise_id"], row["weight_basis"], dict(row).get("weight_meaning", ""))
        group = groups.setdefault(
            key,
            dict(
                name=row["exercise_name"],
                basis=row["weight_basis"],
                meaning=dict(row).get("weight_meaning", ""),
                heaviest=None,
                estimate=None,
            ),
        )
        if group["heaviest"] is None or (
            row["weight_tenths_lb"],
            row["repetitions"],
        ) > (group["heaviest"]["weight_tenths_lb"], group["heaviest"]["repetitions"]):
            group["heaviest"] = row
        if row["repetitions"] <= 10:
            estimate = Fraction(row["weight_tenths_lb"], 10) * (
                1 if row["repetitions"] == 1 else Fraction(30 + row["repetitions"], 30)
            )
            if group["estimate"] is None or estimate > group["estimate"]:
                group["estimate"] = estimate
    return list(groups.values())


def validate_storage(db):
    """Validate audit continuity/current state, ownership, immutable snapshots and aware dates."""
    if db.execute(
        "SELECT 1 FROM body_weights WHERE source='garmin' AND weight_milli_lb%100!=0"
    ).fetchone():
        raise StorageError("Garmin weights require one decimal place.")
    _verify_audits(db)


def _verify_audits(db, expected=None):
    """Verify every lift during maintenance, or one before extending its chain."""
    chains = {}
    if expected is None:
        audits = db.execute("SELECT * FROM ego_lift_audit ORDER BY lift_id,revision")
        actual = {r["id"]: dict(r) for r in db.execute("SELECT * FROM ego_lifts")}
    else:
        audits = db.execute(
            "SELECT * FROM ego_lift_audit WHERE lift_id=? ORDER BY revision",
            (expected["id"],),
        )
        actual = {expected["id"]: expected}
    try:
        for row in audits:
            before = json.loads(row["before_json"]) if row["before_json"] else None
            after = json.loads(row["after_json"])
            last, revision = chains.get(row["lift_id"], (None, 0))
            if (
                before != last
                or row["revision"] != revision + 1
                or after["id"] != row["lift_id"]
                or after["person_id"] != row["person_id"]
            ):
                raise ValueError()
            if (
                after["revision"] != revision
                or datetime.fromisoformat(row["changed_at"]).tzinfo is None
            ):
                raise ValueError()
            if (
                type(after["weight_tenths_lb"]) is not int
                or not 0 <= after["weight_tenths_lb"] <= w.MAX_INTEGER
                or type(after["repetitions"]) is not int
                or not 1 <= after["repetitions"] <= 10000
                or after["deleted"] not in (0, 1)
                or after["weight_basis"] not in ("total", "per_side")
            ):
                raise ValueError()
            if any(
                datetime.fromisoformat(after[k]).tzinfo is None
                for k in ("occurred_at", "created_at", "updated_at")
            ):
                raise ValueError()
            if before and any(
                before[k] != after[k]
                for k in (
                    "id",
                    "person_id",
                    "exercise_id",
                    "exercise_name",
                    "weight_basis",
                    *(("weight_meaning",) if "weight_meaning" in before else ()),
                    "occurred_at",
                    "created_at",
                    "submission_id",
                )
            ):
                raise ValueError()
            if before and before["deleted"]:
                raise ValueError()
            chains[row["lift_id"]] = (after, revision + 1)
        if actual != {identity: pair[0] for identity, pair in chains.items()}:
            raise ValueError()
    except (ValueError, TypeError, KeyError, RecursionError):
        raise StorageError("Ego Lift audit consistency validation failed.") from None
