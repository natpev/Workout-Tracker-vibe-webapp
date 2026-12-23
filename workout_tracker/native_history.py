# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""All schema-16 results come directly from the three workout tables.

Corrections validate the chain under the write lock, then update the current
measurements and append a revision in the same transaction. Reading a result
never requires fetching its audit trail.
"""

from datetime import datetime
from hashlib import sha256
import json
from uuid import uuid4
from zoneinfo import ZoneInfo

from . import catalog, measurements, workouts
from .storage import StorageError


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def clock(instant, zone):
    if instant is None:
        return None
    return (
        datetime.fromisoformat(instant).astimezone(ZoneInfo(zone)).strftime("%H:%M:%S")
    )


def state(parent, entries):
    return dict(
        workout_date=parent["workout_date"],
        occurred_at=parent["occurred_at"],
        entries=[
            {
                k: row[k]
                for k in ("id", "actual_weight_tenths_lb", "increase_next_time", "sets")
            }
            for row in entries
        ],
    )


def check(condition, message):
    if not condition:
        raise StorageError(message)


def read(db, person, identity=None, status="completed"):
    """Three indexed reads even for all-time statistics. No per-entry queries."""
    params = (person, status)
    where = "s.person_id=? AND s.status=?"
    if identity is not None:
        where += " AND s.id=?"
        params += (identity,)
    workouts_by_id = {}
    for row in db.execute(
        f"""SELECT s.*,r.id IS NULL AS routine_deleted FROM workout_sessions s
        LEFT JOIN routines r ON r.id=s.routine_id AND r.person_id=s.person_id WHERE {where}""",
        params,
    ):
        parent = dict(
            row,
            entered_at=row["finished_at"],
            workout_time=clock(row["occurred_at"], row["timezone"]),
        )
        workouts_by_id[row["id"]] = (parent, [])
    if identity is not None and not workouts_by_id:
        raise catalog.MissingRecord("Workout not found for this person.")
    by_id = {}
    join = "FROM workout_sessions s JOIN workout_entries e ON e.session_id=s.id AND e.person_id=s.person_id"
    for row in db.execute(
        f"SELECT e.* {join} WHERE {where} ORDER BY e.session_id,e.position", params
    ):
        entry = dict(row, sets=[])
        by_id[row["id"]] = entry
        workouts_by_id[row["session_id"]][1].append(entry)
    for item in db.execute(
        f"""SELECT t.* {join} JOIN workout_sets t ON t.entry_id=e.id
            WHERE {where} ORDER BY t.entry_id,t.set_index""",
        params,
    ):
        sets = by_id[item["entry_id"]]["sets"]
        check(len(sets) == item["set_index"], "Set order mismatch.")
        sets.append(
            {k: item[k] for k in ("status", "actual_reps", "actual_duration_seconds")}
        )
    for parent, rows in workouts_by_id.values():
        check(
            [r["position"] for r in rows] == list(range(parent["entry_count"])),
            "Exercise order mismatch.",
        )
        for row in rows:
            check(len(row["sets"]) == row["target_sets"], "Missing set.")
    if identity is not None:
        return workouts_by_id[identity]
    from .history import chronology

    return sorted(
        workouts_by_id.values(), key=lambda pair: chronology(pair[0]), reverse=True
    )


def validate_state(parent, rows, value):
    from .history import parse_date

    check(
        set(value) == {"workout_date", "occurred_at", "entries"}, "Invalid audit shape."
    )
    day = parse_date(value["workout_date"])
    if value["occurred_at"] is not None:
        stamp = datetime.fromisoformat(value["occurred_at"])
        check(
            stamp.tzinfo
            and stamp.astimezone(ZoneInfo(parent["timezone"])).date() == day,
            "Workout local date mismatch.",
        )
    for entry, item in zip(rows, value["entries"], strict=True):
        check(
            item["id"] == entry["id"]
            and set(item)
            == {"id", "actual_weight_tenths_lb", "increase_next_time", "sets"},
            "Invalid correction entry.",
        )
        measurements.validate(
            entry, item["actual_weight_tenths_lb"], item["sets"], complete=True
        )
        flag = item["increase_next_time"]
        check(
            flag is None or (type(flag) is int and flag in (0, 1)),
            "Invalid increase flag.",
        )
        check(
            flag is None or any(s["status"] == "completed" for s in item["sets"]),
            "Flag on skipped exercise.",
        )


def validate_chain(db, parent, rows):
    """The original digest anchors the first revision even after several edits."""
    previous = parent["original_digest"]
    revision = 0
    for audit in db.execute(
        "SELECT * FROM workout_corrections WHERE workout_id=? ORDER BY revision",
        (parent["id"],),
    ):
        revision += 1
        before, after = (
            json.loads(audit["before_json"]),
            json.loads(audit["after_json"]),
        )
        check(
            audit["revision"] == revision
            and audit["person_id"] == parent["person_id"]
            and datetime.fromisoformat(audit["corrected_at"]).tzinfo
            and digest(before) == previous,
            "Invalid workout audit chain.",
        )
        validate_state(parent, rows, before)
        validate_state(parent, rows, after)
        previous = digest(after)
    current = state(parent, rows)
    validate_state(parent, rows, current)
    check(
        revision == parent["correction_revision"] and digest(current) == previous,
        "Workout differs from audit.",
    )


def validate(db):
    """Full maintenance and candidate checks. No older schemas are queried here."""
    from .body_weight import verify_audits
    from .ego_lifts import validate_storage
    from .exercise_icons import sanitize

    try:
        verify_audits(db)
        validate_storage(db)
        for (svg,) in db.execute("SELECT svg FROM exercise_icons"):
            check(svg == sanitize(svg), "Invalid exercise artwork.")
        check(
            not db.execute("""SELECT 1 FROM routine_exercises r LEFT JOIN exercise_defaults d
             ON r.exercise_id=d.exercise_id WHERE d.exercise_id IS NULL OR
             (r.weight_basis!='not_configured' AND r.weight_basis!=d.weight_basis)""").fetchone(),
            "Permanent weight basis mismatch.",
        )
        for kind, key, raw, checksum in db.execute("SELECT * FROM migration_evidence"):
            check(checksum == digest([kind, key, raw]), "Invalid migration evidence.")
            json.loads(raw)
        for (person,) in db.execute("SELECT id FROM people"):
            for status in ("completed", "draft", "preparing"):
                for parent, entries in read(db, person, status=status):
                    for key in (
                        "started_at",
                        "created_at",
                        "updated_at",
                        "finished_at",
                    ):
                        if parent[key] is not None:
                            check(
                                datetime.fromisoformat(parent[key]).tzinfo,
                                "Invalid workout timestamp.",
                            )
                    if status == "completed":
                        validate_chain(db, parent, entries)
                    else:
                        check(
                            not db.execute(
                                "SELECT 1 FROM workout_corrections WHERE workout_id=?",
                                (parent["id"],),
                            ).fetchone(),
                            "Unfinished workout has corrections.",
                        )
                        for row in entries:
                            measurements.validate(
                                row, row["actual_weight_tenths_lb"], row["sets"]
                            )
        check(
            not db.execute("""SELECT 1 FROM workout_set_checks c JOIN workout_entries e
              ON c.entry_id=e.id WHERE e.capabilities!=1 OR c.set_index>=e.target_sets""").fetchone(),
            "Invalid draft check.",
        )
        for event in db.execute("SELECT * FROM basis_transitions"):
            check(
                sha256(event["payload_json"].encode()).hexdigest()
                == event["payload_hash"],
                "Weight Basis payload mismatch.",
            )
            assignments = list(
                db.execute(
                    """SELECT a.*, c.workout_id AS corrected, c.corrected_at,
                c.before_json,c.after_json FROM basis_assignments a JOIN workout_corrections c
                ON c.id=a.correction_id WHERE a.transition_id=?""",
                    (event["id"],),
                )
            )
            check(
                len(assignments) == len(json.loads(event["effects_json"])),
                "Missing basis assignments.",
            )
            for a in assignments:
                check(
                    a["workout_id"] == a["corrected"]
                    and a["person_id"] == event["person_id"]
                    and a["exercise_id"] == event["exercise_id"]
                    and a["after_basis"] == event["new_basis"]
                    and a["corrected_at"] == event["created_at"],
                    "Basis association mismatch.",
                )
                for phase in ("before", "after"):
                    values = json.loads(a[phase + "_json"])["entries"]
                    check(
                        any(
                            e["id"] == a["entry_id"]
                            and e["actual_weight_tenths_lb"] == a[phase + "_weight"]
                            for e in values
                        ),
                        "Basis correction mismatch.",
                    )
    except (
        ValueError,
        TypeError,
        LookupError,
        OverflowError,
        catalog.ValidationError,
    ) as error:
        raise StorageError("Canonical workout verification failed.") from error


def snapshot(db, person, routine, zone, occurrence=None):
    """Manual review uses the same frozen session/entry/set model as live entry."""
    definition = catalog.routine(db, person, routine)
    rows = db.execute(
        """SELECT r.*,e.name FROM routine_exercises r JOIN exercises e
            ON e.id=r.exercise_id WHERE r.routine_id=? AND r.person_id=? ORDER BY r.position""",
        (routine, person),
    ).fetchall()
    if not rows:
        raise catalog.ValidationError(
            "Add at least one exercise before starting this routine."
        )
    now = workouts.now()
    stamp = now.isoformat()
    identity = uuid4().hex
    day, instant = occurrence or (
        now.astimezone(ZoneInfo(zone)).date().isoformat(),
        stamp,
    )
    db.execute(
        """INSERT INTO workout_sessions(id,person_id,routine_id,routine_name,timezone,workout_date,
                occurred_at,started_at,created_at,updated_at,source,status,entry_count)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            identity,
            person,
            routine,
            definition["name"],
            zone,
            day,
            instant,
            None if occurrence else stamp,
            stamp,
            stamp,
            "historical" if occurrence else "live",
            "preparing" if occurrence else "draft",
            len(rows),
        ),
    )
    for index, row in enumerate(rows):
        entry = uuid4().hex
        db.execute(
            """INSERT INTO workout_entries(id,session_id,person_id,exercise_id,name,position,
            weight_basis,capabilities,target_sets,target_reps,target_duration_seconds,unit,notes)
            VALUES (:id,:session_id,:person_id,:exercise_id,:name,:position,:weight_basis,:capabilities,
            :target_sets,:target_reps,:target_duration_seconds,:unit,:notes)""",
            dict(row, id=entry, session_id=identity, position=index),
        )
        measurements.insert_sets(
            db,
            entry,
            [dict(status="incomplete", actual_reps=None, actual_duration_seconds=None)]
            * row["target_sets"],
        )
    return identity


def save_results(db, items):
    for item in items:
        db.execute(
            """UPDATE workout_entries SET actual_weight_tenths_lb=:actual_weight_tenths_lb,
                     increase_next_time=:increase_next_time WHERE id=:id""",
            item,
        )
        for index, result in enumerate(item["sets"]):
            db.execute(
                """UPDATE workout_sets SET status=:status,actual_reps=:actual_reps,
                    actual_duration_seconds=:actual_duration_seconds WHERE entry_id=:entry AND set_index=:idx""",
                dict(result, entry=item["id"], idx=index),
            )


def complete(db, person, identity, status):
    parent, rows = read(db, person, identity, status)
    original = state(parent, rows)
    validate_state(parent, rows, original)
    stamp = workouts.now().isoformat()
    db.execute(
        """UPDATE workout_sessions SET status='completed',finished_at=?,updated_at=?,original_digest=?
                  WHERE id=? AND person_id=?""",
        (stamp, stamp, digest(original), identity, person),
    )


def revise(db, parent, rows, after):
    """Grant narrowly scoped SQL writes only after service confirmation and validation."""
    validate_state(parent, rows, after)
    before = state(parent, rows)
    revision = parent["correction_revision"] + 1
    db.create_function("correction_in_progress", 0, lambda: 1)
    try:
        db.execute(
            "INSERT INTO workout_corrections VALUES (?,?,?,?,?,?,?)",
            (
                uuid4().hex,
                parent["id"],
                parent["person_id"],
                revision,
                workouts.now().isoformat(),
                encode(before),
                encode(after),
            ),
        )
        save_results(db, after["entries"])
        db.execute(
            """UPDATE workout_sessions SET workout_date=?,occurred_at=?,correction_revision=?
                      WHERE id=? AND person_id=?""",
            (
                after["workout_date"],
                after["occurred_at"],
                revision,
                parent["id"],
                parent["person_id"],
            ),
        )
    finally:
        db.create_function("correction_in_progress", 0, lambda: 0)
    validate_chain(db, *read(db, parent["person_id"], parent["id"]))
    return revision
