# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Offline/maintenance checks for the immutable schema-16 migration ledger.

No view uses this ledger to produce a workout. An inventory binds all evidence
and closed Weight Basis tables together, including records with no corrections.
Authorized permanent deletion is the only operation that may reduce it.
"""

from datetime import datetime
import json

from .native_history import check, digest, encode


def inventory(evidence, transitions, assignments):
    return dict(
        records=digest(
            sorted(
                (r["kind"], r["source_id"], r["digest"])
                for r in evidence
                if r["kind"] != "inventory"
            )
        ),
        transitions=digest(sorted(encode(dict(r)) for r in transitions)),
        assignments=digest(sorted(encode(dict(r)) for r in assignments)),
    )


def record(kind, key, data):
    raw = encode(data)
    return dict(
        kind=kind, source_id=key, record_json=raw, digest=digest([kind, key, raw])
    )


def current(db):
    return inventory(
        *(
            db.execute(f"SELECT * FROM {table}")
            for table in (
                "migration_evidence",
                "basis_transitions",
                "basis_assignments",
            )
        )
    )


def after_deletion(db):
    """Caller verified the ledger before removing any reviewed records."""
    manifest = record("inventory", "16", current(db))
    result = db.execute(
        """UPDATE migration_evidence SET record_json=:record_json,digest=:digest
        WHERE kind='inventory' AND source_id='16'""",
        manifest,
    )
    check(result.rowcount == 1, "Missing migration inventory.")


def verify(db):
    from .basis import audit_weight

    manifest = None
    mapping = {}
    for kind, key, raw, checksum in db.execute("SELECT * FROM migration_evidence"):
        check(checksum == digest([kind, key, raw]), "Invalid migration evidence.")
        data = json.loads(raw)
        if kind == "inventory":
            check(key == "16", "Unknown inventory.")
            manifest = data
        elif kind == "ego_audit":
            check(
                data["id"] == key
                and db.execute(
                    "SELECT 1 FROM ego_lift_audit WHERE id=? AND lift_id=? AND revision=?",
                    (key, data["lift_id"], data["revision"]),
                ).fetchone(),
                "Missing Ego audit.",
            )
        else:
            check(kind in ("session", "draft"), "Unknown evidence type.")
            source = data["parent"]
            parent = db.execute(
                "SELECT * FROM workout_sessions WHERE id=?", (key,)
            ).fetchone()
            check(
                parent
                and all(
                    parent[k] == source[k]
                    for k in ("person_id", "routine_id", "routine_name", "timezone")
                ),
                "Mismatched migration ownership.",
            )
            entries = {
                e["id"]: e
                for e in db.execute(
                    "SELECT * FROM workout_entries WHERE session_id=?", (key,)
                )
            }
            check(len(entries) == len(data["entries"]), "Missing migrated entry.")
            for row in data["entries"]:
                new = data["mapping"][row["id"]] if kind == "session" else row["id"]
                check(
                    new in entries
                    and entries[new]["exercise_id"] == row["exercise_id"],
                    "Mismatched migrated exercise.",
                )
                mapping[key, new] = (source["id"], row["id"], row["weight_basis"])
            if kind == "session":
                for audit in data["corrections"]:
                    check(
                        db.execute(
                            """SELECT 1 FROM workout_corrections WHERE id=? AND workout_id=?
                        AND person_id=? AND revision=? AND corrected_at=?""",
                            (
                                audit["id"],
                                key,
                                source["person_id"],
                                audit["revision"],
                                audit["corrected_at"],
                            ),
                        ).fetchone(),
                        "Missing migrated correction.",
                    )
    check(manifest == current(db), "Migration evidence inventory differs.")
    chain = {}
    last_basis = {}
    for event in db.execute(
        "SELECT * FROM basis_transitions ORDER BY person_id,exercise_id,revision"
    ):
        key = event["person_id"], event["exercise_id"]
        old, index = chain.get(key, ("not_configured", 0))
        check(
            event["revision"] == index + 1
            and old == event["old_basis"]
            and datetime.fromisoformat(event["created_at"]).tzinfo
            and digest(json.loads(event["payload_json"])) == event["payload_hash"],
            "Invalid Weight Basis revision.",
        )
        chain[key] = (event["new_basis"], index + 1)
        effects = []
        for a in db.execute(
            """SELECT a.*,c.workout_id AS corrected,c.corrected_at,
                    c.before_json,c.after_json FROM basis_assignments a JOIN workout_corrections c
                    ON c.id=a.correction_id WHERE a.transition_id=?""",
            (event["id"],),
        ):
            link = a["workout_id"], a["entry_id"]
            old_session, old_entry, initial = mapping[link]
            check(
                a["workout_id"] == a["corrected"]
                and (a["person_id"], a["exercise_id"]) == key
                and a["before_basis"] == last_basis.get(link, initial)
                and a["after_basis"] == event["new_basis"]
                and a["corrected_at"] == event["created_at"]
                and audit_weight(
                    a["before_weight"], a["before_basis"], a["after_basis"]
                )
                == a["after_weight"],
                "Basis association mismatch.",
            )
            last_basis[link] = a["after_basis"]
            effect = {
                field: a[field]
                for field in (
                    "before_basis",
                    "after_basis",
                    "before_weight",
                    "after_weight",
                    "correction_id",
                )
            }
            effects.append(dict(effect, entry_id=old_entry, workout_id=old_session))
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
        check(
            sorted(map(encode, effects))
            == sorted(map(encode, json.loads(event["effects_json"]))),
            "Invalid assignment evidence.",
        )
    for (session, entry), basis in last_basis.items():
        check(
            db.execute(
                "SELECT 1 FROM workout_entries WHERE session_id=? AND id=? AND weight_basis=?",
                (session, entry, basis),
            ).fetchone(),
            "Effective Weight Basis mismatch.",
        )
