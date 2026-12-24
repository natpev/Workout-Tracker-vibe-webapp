# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Independent source-to-plan checks before replacing any tables on the copy.

The projector derives values from archived originals and corrections. Compare
against the *persisted* schema-15 results as well. This catches an internally
consistent but incorrect conversion before it can become its own reference.
"""

from collections import Counter, defaultdict
import json

from . import archive_history as history
from .storage import StorageError


def require(ok, label):
    if not ok:
        raise StorageError(
            "Schema 16 conversion refused. Source mismatch in " + label + "."
        )


def unchanged_records(db, tables, evidence):
    """Read the original tables again, independently of the projection inventory.

    Compare complete cells and multiplicity, not just counts. The only approved
    Ego change is removing the retired label. Keep each original audit verbatim.
    """

    def compare_rows(name, expected):
        encode = history.json_text
        require(
            Counter(map(encode, expected)) == Counter(map(encode, tables[name])), name
        )

    for name in (
        "people",
        "exercises",
        "routines",
        "exercise_icons",
        "body_weights",
        "body_weight_audit",
        "basis_transitions",
    ):
        compare_rows(name, (dict(row) for row in db.execute(f"SELECT * FROM {name}")))
    compare_rows(
        "workout_set_checks",
        (
            dict(r)
            for r in db.execute("""
        SELECT c.* FROM workout_set_checks c
        JOIN workout_entries e ON e.id=c.entry_id
        JOIN workout_sessions s ON s.id=e.session_id
        WHERE s.status IN ('draft','completed')""")
        ),
    )
    compare_rows(
        "ego_lifts",
        (
            {k: r[k] for k in r.keys() if k != "weight_meaning"}
            for r in db.execute("SELECT * FROM ego_lifts")
        ),
    )
    audits = []
    for row in db.execute("SELECT * FROM ego_lift_audit"):
        require(
            evidence.pop(("ego_audit", row["id"]), None) == dict(row),
            "original Ego revision",
        )
        audit = dict(row)
        for field in ("before_json", "after_json"):
            if row[field] is not None:
                payload = json.loads(row[field])
                del payload["weight_meaning"]
                audit[field] = history.json_text(payload)
        audits.append(audit)
    compare_rows("ego_lift_audit", audits)


def check_evidence(db, link, source, draft, rows, evidence):
    """Check original snapshots and provenance even if an incorrect plan was rehashed."""
    kind = "draft" if draft else "session"
    key = (kind, link["new"])
    require(key in evidence, "missing source evidence")
    archived = evidence.pop(key)
    require(archived["parent"] == dict(source), "source session")
    if draft:
        require(archived["entries"] == rows, "draft snapshots")
        return
    old = link["old"]
    _, originals = history.original(db, source["person_id"], old)
    require(
        archived["entries"] == originals and archived["mapping"] == link["entries"],
        "original entries and mappings",
    )
    require(
        archived["corrections"]
        == [
            dict(r)
            for r in db.execute(
                "SELECT * FROM workout_corrections WHERE workout_id=? ORDER BY revision",
                (old,),
            )
        ],
        "original correction payloads",
    )
    if link["source"] == "historical":
        form = dict(
            db.execute(
                "SELECT * FROM historical_forms WHERE id=?", (source["form_id"],)
            ).fetchone()
        )
        require(
            link["form_id"] == form["id"]
            and archived["form"] == dict(form, linked=old),
            "submitted snapshot payload",
        )
    else:
        require(archived["form"] is None and link["form_id"] is None, "unexpected form")
    origins = {}
    for row in rows:
        if "origins" not in row:
            continue
        lineage = [dict(value) for value in row["origins"]]
        if row["legacy_duration_seconds"] is not None:
            for item, origin in zip(row["sets"], lineage, strict=True):
                if (item["status"] == "completed"
                        and origin["actual_duration_seconds"] == "prescription"):
                    origin["actual_duration_seconds"] = "exercise_duration"
        origins[link["entries"][row["id"]]] = lineage
    require(archived["origins"] == origins, "measurement provenance")


def compare(db, tables, report):
    evidence = {
        (r["kind"], r["source_id"]): json.loads(r["record_json"])
        for r in tables["migration_evidence"]
        if r["kind"] != "inventory"
    }
    unchanged_records(db, tables, evidence)
    report["checks"].append(
        "Independent comparison of people, routines, icons, body weights, Ego and draft checks"
    )
    sessions = {s["id"]: s for s in tables["workout_sessions"]}
    entries = {e["id"]: e for e in tables["workout_entries"]}
    sets = defaultdict(dict)
    for result in tables["workout_sets"]:
        key = result["entry_id"]
        idx = result["set_index"]
        require(idx not in sets[key], "set identity")
        sets[key][idx] = {
            k: result[k] for k in ("actual_reps", "actual_duration_seconds", "status")
        }
    seen = set()
    matched = set()
    revisions = defaultdict(list)
    for audit in tables["workout_corrections"]:
        revisions[audit["workout_id"]].append(audit)
    for link in report["mappings"]:
        old, new = link["old"], link["new"]
        dest = sessions[new]
        require(
            (link["source"], old) not in seen and dest["source"] == link["source"],
            "workout mapping",
        )
        seen.add((link["source"], old))
        manual = dest["source"] == "historical"
        table = "historical_workouts" if manual else "workout_sessions"
        source = db.execute(f"SELECT * FROM {table} WHERE id=?", (old,)).fetchone()
        person = source["person_id"]
        draft = not manual and source["status"] == "draft"
        require(dest["status"] == ("draft" if draft else "completed"), "workout status")
        if draft:
            parent = dict(source, occurred_at=source["started_at"])
            rows = history.live_entries(db, person, old)
        else:
            parent, rows = history.effective(db, person, old)
        check_evidence(db, link, source, draft, rows, evidence)
        for field in (
            "person_id",
            "routine_id",
            "routine_name",
            "timezone",
            "workout_date",
            "occurred_at",
            "entry_count",
        ):
            require(dest[field] == parent[field], field)
        if manual:
            require(
                dest["started_at"] is None
                and dest["finished_at"] == source["entered_at"],
                "manual timestamps",
            )
            form = db.execute(
                "SELECT * FROM historical_forms WHERE id=? AND person_id=?",
                (source["form_id"], person),
            ).fetchone()
            require(
                len(json.loads(form["snapshots_json"])) == len(rows)
                and form["prepared_at"] == dest["created_at"],
                "submitted form",
            )
        else:
            for field in (
                "started_at",
                "updated_at",
                "finished_at",
                "revision",
                "current_position",
            ):
                require(dest[field] == source[field], field)
        expected = (
            [
                tuple(a)
                for a in db.execute(
                    "SELECT id,person_id,revision,corrected_at FROM workout_corrections WHERE workout_id=? ORDER BY revision",
                    (old,),
                )
            ]
            if not draft
            else []
        )
        require(
            expected
            == [
                (a["id"], a["person_id"], a["revision"], a["corrected_at"])
                for a in revisions[new]
            ],
            "correction links",
        )
        for i, row in enumerate(rows):
            key = link["entries"][row["id"]]
            entry = entries[key]
            require(
                key not in matched
                and entry["position"] == i
                and entry["session_id"] == new
                and entry["person_id"] == person,
                "entry identity",
            )
            matched.add(key)
            for field in (
                "exercise_id",
                "name",
                "target_sets",
                "target_reps",
                "target_duration_seconds",
                "unit",
                "notes",
                "weight_basis",
                "actual_weight_tenths_lb",
                "increase_next_time",
            ):
                require(row[field] == entry[field], field)
            if row.get("capabilities") is None:
                require(draft, "missing normalized record")
                caps = {"weight": 3, "time": 4, "weight_duration": 5}[
                    row["measurement_type"]
                ]
                reps = row.get("actual_reps") or [None] * row["target_sets"]
                expected_sets = [
                    dict(
                        status="incomplete",
                        actual_reps=r,
                        actual_duration_seconds=row["actual_duration_seconds"],
                    )
                    for r in reps
                ]
            else:
                caps = row["capabilities"]
                expected_sets = [dict(s) for s in row["sets"]]
                recorded = row.get("legacy_duration_seconds")
                if recorded is not None:
                    for index, item in enumerate(expected_sets):
                        source = row["origins"][index]["actual_duration_seconds"]
                        if item["status"] == "completed" and source == "prescription":
                            item["actual_duration_seconds"] = recorded
            require(
                entry["capabilities"] == caps
                and sets[key] == dict(enumerate(expected_sets)),
                "native set results",
            )
    require(
        matched == set(entries) == set(sets) and len(seen) == len(sessions),
        "unmatched records",
    )
    require(not evidence, "extra source evidence")
    mappings = {
        link["old"]: link
        for link in report["mappings"]
        if sessions[link["new"]]["status"] == "completed"
    }
    assignments = []
    for row in db.execute("SELECT * FROM basis_assignments"):
        mapping = mappings[row["workout_id"]]
        assignments.append(
            dict(
                row,
                workout_id=mapping["new"],
                entry_id=mapping["entries"][row["entry_id"]],
            )
        )
    require(
        Counter(map(history.json_text, assignments))
        == Counter(map(history.json_text, tables["basis_assignments"])),
        "basis assignment payloads",
    )
    report["checks"].append(
        "Original snapshots, correction payloads, provenance and Weight Basis mappings"
    )
    report["checks"].append(
        "Independent comparison to stored results, per-form counts, timestamps, ownership and correction IDs"
    )
