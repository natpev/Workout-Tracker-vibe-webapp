# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Synthetic rows for migration tests only. No application writes to retired schemas."""

from uuid import uuid4

from workout_tracker import ego_lifts


def archived_lift(db, person, exercise):
    """A schema 14/15 attempt including the retired label in its audit evidence."""
    assert db.execute("PRAGMA user_version").fetchone()[0] in (14, 15)
    identity = uuid4().hex
    stamp = "2020-01-01T09:00:00+00:00"
    db.execute(
        """INSERT INTO ego_lifts
           (id,person_id,exercise_id,exercise_name,weight_basis,weight_meaning,
            weight_tenths_lb,repetitions,occurred_at,created_at,updated_at,submission_id)
           SELECT ?,?,e.id,e.name,d.weight_basis,d.weight_meaning,500,2,?,?,?,?
           FROM exercises e JOIN exercise_defaults d ON d.exercise_id=e.id WHERE e.id=?""",
        (identity, person, stamp, stamp, stamp, uuid4().hex, exercise),
    )
    ego_lifts.audit(db, None, ego_lifts.record(db, person, identity))
    return identity
