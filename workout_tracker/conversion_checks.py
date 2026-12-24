# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Independent source-to-plan checks before replacing any tables on the copy.

The projector derives values from archived originals and corrections. Compare
against the *persisted* schema-15 results as well. This catches an internally
consistent but incorrect conversion before it can become its own reference.
"""

from collections import defaultdict
import json

from . import archive_history as history
from .storage import StorageError


def require(ok, label):
    if not ok:
        raise StorageError(
            "Schema 16 conversion refused. Source mismatch in " + label + "."
        )


def compare(db, tables, report):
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
                if (
                    row.get("prefer_legacy_duration")
                    and row.get("legacy_duration_seconds") is not None
                ):
                    for item in expected_sets:
                        if item["status"] == "completed":
                            item["actual_duration_seconds"] = row[
                                "legacy_duration_seconds"
                            ]
            require(
                entry["capabilities"] == caps
                and sets[key] == dict(enumerate(expected_sets)),
                "native set results",
            )
    require(
        matched == set(entries) == set(sets) and len(seen) == len(sessions),
        "unmatched records",
    )
    report["checks"].append(
        "Independent comparison to stored results, per-form counts, timestamps, ownership and correction IDs"
    )
