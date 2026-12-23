# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Project confirmed hard deletions under the existing transaction and guards.

Only the reviewed exercise may disappear from mixed workouts. Project both
sides of every revision and invalidate previously opened correction forms.
"""

from uuid import uuid4
import json

from . import native_history as native, workouts
from .deletions import reorder


def project(audits, removed):
    """Filter by entry ID in the corresponding namespace, never by name."""
    for row in audits:
        for column in ("before_json", "after_json"):
            state = json.loads(row[column])
            state["entries"] = [r for r in state["entries"] if r["id"] not in removed]
            row[column] = native.encode(state)
        yield row


def evidence(db, session, exercise):
    """Remove the selected identity from the frozen source evidence as well."""
    for kind, raw in db.execute(
        "SELECT kind,record_json FROM migration_evidence WHERE source_id=? AND kind IN ('session','draft')",
        (session,),
    ).fetchall():
        data = json.loads(raw)
        removed = {r["id"] for r in data["entries"] if r["exercise_id"] == exercise}
        data["entries"] = [r for r in data["entries"] if r["id"] not in removed]
        data["parent"]["entry_count"] = len(data["entries"])
        if kind == "session":
            for old in removed:
                mapped = data["mapping"].pop(old)
                data["origins"].pop(mapped, None)
            data["corrections"] = list(project(data["corrections"], removed))
            if data["form"]:
                form = data["form"]
                form["snapshots_json"] = native.encode(
                    [
                        r
                        for r in json.loads(form["snapshots_json"])
                        if r["exercise_id"] != exercise
                    ]
                )
        value = native.encode(data)
        db.execute(
            """UPDATE migration_evidence SET record_json=?,digest=?
                      WHERE kind=? AND source_id=?""",
            (value, native.digest([kind, session, value]), kind, session),
        )


def remove(db, exercise):
    """Called only after confirmation and acquisition of the deletion capability."""
    sessions = db.execute(
        """SELECT DISTINCT s.* FROM workout_sessions s
        JOIN workout_entries e ON s.id=e.session_id WHERE e.exercise_id=?""",
        (exercise,),
    ).fetchall()
    for parent in sessions:
        identity = parent["id"]
        person = parent["person_id"]
        native.check(parent["status"] != "draft", "Exercise in active workout.")
        removed = {
            r[0]
            for r in db.execute(
                "SELECT id FROM workout_entries WHERE session_id=? AND exercise_id=?",
                (identity, exercise),
            )
        }
        count = parent["entry_count"] - len(removed)
        if not count or parent["status"] == "preparing":
            db.execute(
                "DELETE FROM migration_evidence WHERE kind IN ('session','draft') AND source_id=?",
                (identity,),
            )
            db.execute("DELETE FROM workout_entries WHERE session_id=?", (identity,))
            db.execute(
                "DELETE FROM workout_corrections WHERE workout_id=?", (identity,)
            )
            db.execute("DELETE FROM workout_sessions WHERE id=?", (identity,))
            continue
        evidence(db, identity, exercise)
        db.execute(
            "DELETE FROM workout_entries WHERE session_id=? AND exercise_id=?",
            (identity, exercise),
        )
        reorder(db, "workout_entries", "session_id", identity)
        db.execute(
            """UPDATE workout_sessions SET entry_count=?,current_position=min(current_position,?)
            WHERE id=?""",
            (count, count - 1, identity),
        )
        audits = [
            dict(a)
            for a in db.execute(
                "SELECT * FROM workout_corrections WHERE workout_id=? ORDER BY revision",
                (identity,),
            )
        ]
        for audit in project(audits, removed):
            db.execute(
                """UPDATE workout_corrections SET before_json=:before_json,
                          after_json=:after_json WHERE id=:id""",
                audit,
            )
        current = native.state(*native.read(db, person, identity))
        first = json.loads(audits[0]["before_json"]) if audits else current
        value = native.encode(current)
        db.execute(
            "INSERT INTO workout_corrections VALUES (?,?,?,?,?,?,?)",
            (
                uuid4().hex,
                identity,
                person,
                parent["correction_revision"] + 1,
                workouts.now().isoformat(),
                value,
                value,
            ),
        )
        db.execute(
            """UPDATE workout_sessions SET original_digest=?,correction_revision=correction_revision+1
            WHERE id=?""",
            (native.digest(first), identity),
        )
    db.execute("DELETE FROM exercises WHERE id=?", (exercise,))
    native.check(
        not db.execute("PRAGMA foreign_key_check").fetchone(), "Orphans after deletion."
    )
    from .native_audit import after_deletion

    after_deletion(db)
    native.validate(db)
