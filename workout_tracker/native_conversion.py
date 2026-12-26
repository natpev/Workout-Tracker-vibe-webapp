# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Explicit schema-15 to 16 projection, used only by offline migration.

First account for every source relationship on a verified schema-15 copy.
Only then replace tables on the isolated candidate. Retain the projected cells
until the final on-disk comparison, including SQL NULL and every audit revision.
"""

from collections import Counter
from hashlib import sha256
import json
import sqlite3
from uuid import NAMESPACE_URL, uuid5

from . import configuration_protection as protection, archive_history as history, measurements
from .archive_measurements import LEGACY
from .native_schema import OBJECTS
from .normalized_history import derive
from .storage import StorageError

CONFIG = (
    "weight_basis",
    "capabilities",
    "target_sets",
    "target_reps",
    "target_duration_seconds",
    "unit",
    "notes",
)
ENTRY = ("exercise_id", "name", "position", *CONFIG)
RESULT = ("actual_weight_tenths_lb", "increase_next_time")
UNCHANGED = (
    "people",
    "exercises",
    "routines",
    "exercise_icons",
    "body_weights",
    "body_weight_audit",
    "basis_transitions",
)


def require(condition, reason):
    if not condition:
        raise StorageError("Schema 16 conversion refused. " + reason)


def fields(row, names):
    return {key: row[key] for key in names}


def allocate(identity, used, reserved, kind):
    """Preserve IDs unless a separate historical namespace actually collides."""
    result = identity
    if result in used:
        result = uuid5(NAMESPACE_URL, f"workout-tracker/{kind}/{identity}").hex
        require(result not in used | reserved, "Conflicting identifier mapping.")
    used.add(result)
    return result


def measurement(row, draft=False):
    """Project one original or corrected state. Explicit per-set edits win."""
    record = fields(row, RESULT)
    if row["capabilities"] is not None:
        return dict(record, sets=row["sets"]), None
    if draft:
        # A draft never inherits the completion assumptions. Keep partial values.
        reps = row.get("actual_reps") or [None] * row["target_sets"]
        seconds = row["actual_duration_seconds"]
        sets = [
            dict(status="incomplete", actual_reps=r, actual_duration_seconds=seconds)
            for r in reps
        ]
        return dict(record, sets=sets), None
    normalized = derive(row)
    sets = [dict(s) for s in normalized["sets"]]
    origins = [dict(s) for s in normalized["origins"]]
    duration = row["actual_duration_seconds"]
    # The old preference controlled an entire chart, even if only one
    # set was corrected. Apply the approved rule to each set independently.
    if duration is not None:
        for item, origin in zip(sets, origins, strict=True):
            if (item["status"] == "completed"
                    and origin["actual_duration_seconds"] == "prescription"):
                item["actual_duration_seconds"] = duration
                origin["actual_duration_seconds"] = "exercise_duration"
    return dict(record, sets=sets), origins


def native_state(rows, state, mapping):
    """Translate every revision independently, never applying basis arithmetic."""
    items = []
    for row, value in zip(rows, state["entries"], strict=True):
        raw = dict(row, **value)
        raw["actual_reps"] = value.get("actual_reps")
        record, _ = measurement(raw)
        items.append(dict(id=mapping[row["id"]], **record))
    return dict(
        workout_date=state["workout_date"],
        occurred_at=state["occurred_at"],
        entries=items,
    )


def counts(db):
    return {
        r[0]: db.execute(f'SELECT count(*) FROM "{r[0]}"').fetchone()[0]
        for r in db.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }


def project(db, report):
    """Collect a deterministic conversion ledger from the fully checked source."""
    tables = {
        name: [] for name, sql in OBJECTS.items() if sql.startswith("CREATE TABLE")
    }
    totals = Counter()
    report.update(
        stage15_counts=counts(db), conversions=totals, mappings=[], inferred=[]
    )

    def evidence(kind, key, value):
        from .native_audit import record

        tables["migration_evidence"].append(record(kind, key, value))

    for name in UNCHANGED:
        tables[name] = [dict(row) for row in db.execute(f"SELECT * FROM {name}")]
    for name in ("exercise_defaults", "routine_exercises"):
        for row in db.execute(f"SELECT * FROM {name}"):
            data = dict(row)
            if name == "exercise_defaults":
                basis = db.execute(
                    "SELECT basis FROM exercise_weight_basis WHERE exercise_id=?",
                    (row["exercise_id"],),
                ).fetchone()
                if basis:
                    data["weight_basis"] = basis[0]
            if data.pop("measurement_type") != "flex":
                totals[name + "_converted"] += 1
            data.pop("weight_meaning")
            tables[name].append(data)
    for name in ("ego_lifts", "ego_lift_audit"):
        for row in db.execute(f"SELECT * FROM {name}"):
            data = dict(row)
            if name == "ego_lifts":
                data.pop("weight_meaning")
            else:
                evidence("ego_audit", data["id"], data)
                for column in ("before_json", "after_json"):
                    if data[column] is not None:
                        payload = json.loads(data[column])
                        payload.pop("weight_meaning")
                        data[column] = history.json_text(payload)
            tables[name].append(data)

    # A submitted form is evidence for its one workout, never a second result.
    forms = {}
    for form in db.execute("""SELECT f.*,w.id AS linked FROM historical_forms f
        LEFT JOIN historical_workouts w ON w.form_id=f.id AND w.person_id=f.person_id"""):
        submitted = form["linked"] is not None
        prefix = "submitted" if submitted else "unused"
        totals[prefix + "_forms"] += 1
        length = len(json.loads(form["snapshots_json"]))
        totals[prefix + "_snapshots"] += length
        if submitted:
            forms[form["linked"]] = dict(form)
    require(
        totals["submitted_snapshots"] == report["stage15_counts"]["historical_entries"],
        "Submitted snapshots and entries differ.",
    )
    sessions = {r[0] for r in db.execute("SELECT id FROM workout_sessions")}
    entries = {r[0] for r in db.execute("SELECT id FROM workout_entries")}
    past_sessions = {r[0] for r in db.execute("SELECT id FROM historical_workouts")}
    past_entries = {r[0] for r in db.execute("SELECT id FROM historical_entries")}
    require(past_sessions == set(forms), "Historical form association failed.")
    mapped = {}
    links = {}
    for source, table in (
        ("live", "workout_sessions"),
        ("historical", "historical_workouts"),
    ):
        for row in db.execute(f"SELECT * FROM {table} ORDER BY id"):
            old = row["id"]
            owner = row["person_id"]
            manual = source == "historical"
            if not manual and row["status"] == "discarded":
                totals["discarded_sessions"] += 1
                totals["discarded_entries"] += row["entry_count"]
                continue
            draft = not manual and row["status"] == "draft"
            new = allocate(old, sessions, past_sessions, "session") if manual else old
            if draft:
                parent = dict(row, occurred_at=row["started_at"], correction_revision=0)
                originals = history.live_entries(db, owner, old)
                effective = originals
            else:
                parent, originals = history.original(db, owner, old)
                effective_parent, effective = history.raw_effective(db, owner, old)
                require(parent["source"] == source, "Ambiguous session ownership.")
                parent = effective_parent
                mapped[old] = new
            target = fields(
                parent,
                (
                    "person_id",
                    "routine_id",
                    "routine_name",
                    "timezone",
                    "workout_date",
                    "occurred_at",
                    "entry_count",
                    "correction_revision",
                    "status",
                    "finished_at",
                ),
            )
            target.update(
                id=new,
                source=source,
                original_digest=None,
                started_at=None if manual else row["started_at"],
                created_at=forms[old]["prepared_at"] if manual else row["started_at"],
                updated_at=row["entered_at"] if manual else row["updated_at"],
                revision=0 if manual else row["revision"],
                current_position=0 if manual else row["current_position"],
            )
            tables["workout_sessions"].append(target)
            mapping = {}
            provenance = {}
            for original, result in zip(originals, effective, strict=True):
                entry_id = original["id"]
                key = (
                    allocate(entry_id, entries, past_entries, "entry")
                    if manual
                    else entry_id
                )
                mapping[entry_id] = key
                if not draft:
                    links[old, entry_id] = key
                entry = fields(result, ENTRY)
                data, origins = measurement(result, draft)
                sets = data.pop("sets")
                if entry["capabilities"] is None:
                    entry["capabilities"] = LEGACY[
                        result["measurement_type"]
                    ]
                    totals["legacy_draft" if draft else "legacy_completed"] += 1
                if origins:
                    provenance[key] = origins
                    inferred = [
                        i + 1
                        for i, o in enumerate(origins)
                        if o["actual_reps"] == "prescription"
                    ]
                    if inferred:
                        report["inferred"].append(
                            dict(entry_id=key, repetition_sets=inferred)
                        )
                    if result["actual_duration_seconds"] is not None:
                        totals["timed"] += 1
                    if (
                        entry["capabilities"] & 1
                        and data["actual_weight_tenths_lb"] is None
                    ):
                        totals["skipped_weight"] += 1
                entry.update(id=key, person_id=owner, session_id=new, **data)
                measurements.validate(
                    entry, entry["actual_weight_tenths_lb"], sets, complete=not draft
                )
                tables["workout_entries"].append(entry)
                for index, item in enumerate(sets):
                    tables["workout_sets"].append(
                        dict(entry_id=key, set_index=index, **item)
                    )
            report["mappings"].append(
                dict(
                    source=source,
                    old=old,
                    new=new,
                    entries=mapping,
                    form_id=row["form_id"] if manual else None,
                )
            )
            if draft:
                totals["drafts"] += 1
                evidence("draft", new, dict(parent=dict(row), entries=originals))
                continue
            first = native_state(
                originals, history.value_state(parent, originals), mapping
            )
            audits = []
            for audit in db.execute(
                "SELECT * FROM workout_corrections WHERE workout_id=? ORDER BY revision",
                (old,),
            ):
                audits.append(dict(audit))
                native = dict(audit, workout_id=new)
                for column in ("before_json", "after_json"):
                    state = native_state(originals, json.loads(audit[column]), mapping)
                    native[column] = history.json_text(state)
                tables["workout_corrections"].append(native)
            if audits:
                first = native_state(
                    originals, json.loads(audits[0]["before_json"]), mapping
                )
            target["original_digest"] = sha256(
                history.json_text(first).encode()
            ).hexdigest()
            evidence(
                "session",
                new,
                dict(
                    parent=dict(row),
                    entries=originals,
                    form=forms.get(old),
                    corrections=audits,
                    mapping=mapping,
                    origins=provenance,
                ),
            )
    for assignment in db.execute("SELECT * FROM basis_assignments"):
        old = assignment["workout_id"]
        tables["basis_assignments"].append(
            dict(
                assignment,
                workout_id=mapped[old],
                entry_id=links[old, assignment["entry_id"]],
            )
        )
    for row in db.execute("""SELECT c.*,s.status FROM workout_set_checks c JOIN workout_entries e
                             ON e.id=c.entry_id JOIN workout_sessions s ON s.id=e.session_id"""):
        if row["status"] != "discarded":
            tables["workout_set_checks"].append(
                fields(row, ("entry_id", "set_index", "done"))
            )
    source = report["stage15_counts"]
    require(
        len(mapped) == source["workout_registry"]
        and len(tables["workout_sessions"]) == len(mapped) + totals["drafts"]
        and len(tables["workout_entries"])
        == source["workout_entries"]
        + source["historical_entries"]
        - totals["discarded_entries"]
        and len(tables["workout_corrections"]) == source["workout_corrections"]
        and totals["legacy_completed"]
        == source["normalized_historical_entries"] + source["normalized_live_entries"],
        "Unaccounted workout, entry or revision.",
    )
    from .native_audit import inventory

    evidence(
        "inventory",
        "16",
        inventory(
            tables["migration_evidence"],
            tables["basis_transitions"],
            tables["basis_assignments"],
        ),
    )
    return tables


def verify_projection(db, tables):
    """Compare all values and associations independently of insertion order."""
    for name, expected in tables.items():
        actual = [dict(row) for row in db.execute(f"SELECT * FROM {name}")]
        require(
            Counter(map(history.json_text, actual))
            == Counter(map(history.json_text, expected)),
            f"Candidate differs from projection in {name}.",
        )


def upgrade(db, report):
    """Replace active structures only in the distinct, verified candidate."""
    from .maintenance import logical_check_connection
    from .storage import RELEASED_OBJECTS, _verify_contents

    require(
        db.execute("PRAGMA user_version").fetchone()[0] == 15, "Expected schema 15."
    )
    db.row_factory = None
    from .storage import _check_schema
    from .conversion_checks import compare

    _check_schema(db, report["storage_id"], "schema-15-intermediate")
    _verify_contents(db, 15)
    protected = protection.capture(db)
    tables = project(db, report)
    report["stage"] = "independent source comparison"
    compare(db, tables, report)
    report["stage"] = "candidate rebuild and cell comparison"
    allowed = {}
    for (table, key), values in protected.items():
        if "weight_meaning" in values:
            allowed[table, key, "weight_meaning"] = (
                values["weight_meaning"],
                None,
                "Case 9 removal",
            )
        if table == "exercise_defaults" and values["weight_basis"] == "not_configured":
            basis = db.execute(
                "SELECT basis FROM exercise_weight_basis WHERE exercise_id=?", (key,)
            ).fetchone()
            if basis:
                allowed[table, key, "weight_basis"] = (
                    "not_configured",
                    basis[0],
                    "Case 18 permanent basis",
                )
    db.execute("PRAGMA foreign_keys=OFF")
    db.execute("PRAGMA secure_delete=ON")
    db.execute("BEGIN IMMEDIATE")
    try:
        for name, sql in RELEASED_OBJECTS[15].items():
            if sql.startswith("CREATE TRIGGER"):
                db.execute(f'DROP TRIGGER "{name}"')
        for name, sql in RELEASED_OBJECTS[15].items():
            if sql.startswith("CREATE TABLE") and name not in (
                "storage_metadata",
                "schema_migrations",
            ):
                db.execute(f'DROP TABLE "{name}"')
        for name, rows in tables.items():
            db.execute(OBJECTS[name])
            if rows:
                columns = list(rows[0])
                db.executemany(
                    f"INSERT INTO {name} ({','.join(columns)}) VALUES ({','.join(':' + k for k in columns)})",
                    rows,
                )
        for sql in OBJECTS.values():
            if not sql.startswith("CREATE TABLE"):
                db.execute(sql)
        db.execute("INSERT INTO schema_migrations VALUES (16,'canonical_workouts')")
        db.execute("PRAGMA user_version=16")
        protection.verify(protected, protection.capture(db), allowed)
        verify_projection(db, tables)
        logical_check_connection(db, 16)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.execute("PRAGMA foreign_keys=ON")
        db.row_factory = None
    return tables
