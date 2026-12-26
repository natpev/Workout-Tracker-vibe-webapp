# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Read only ordering keys and filter labels under the existing session lock.

The session already has its corrected local date and nullable occurrence.
Never join audits to reconstruct the current workout during navigation.
"""

from datetime import datetime, timezone


def utc_key(value):
    """Compare full instants across offsets/folds without rounding microseconds."""
    if not value:
        return ""
    return (
        datetime.fromisoformat(value)
        .astimezone(timezone.utc)
        .isoformat(timespec="microseconds")
    )


def ordered_ids(
    db, person, *, start="", end="", routine="", exercise="", limit=-1, offset=0
):
    """Page by effective occurrence with a stable identity tie-breaker."""
    db.create_function("utc_key", 1, utc_key, deterministic=True)
    parameters = dict(
        person=person,
        start=start,
        end=end,
        routine=routine,
        exercise=exercise,
        limit=limit,
        offset=offset,
    )
    sql = """SELECT id FROM workout_sessions WHERE person_id=:person AND status='completed'
             AND (:start='' OR workout_date>=:start) AND (:end='' OR workout_date<=:end)
             AND (:routine='' OR routine_id=:routine)
             AND (:exercise='' OR id IN (SELECT session_id FROM workout_entries
                 WHERE person_id=:person AND exercise_id=:exercise))
             ORDER BY workout_date DESC, utc_key(occurred_at) DESC, finished_at DESC,id DESC
             LIMIT :limit OFFSET :offset"""
    for row in db.execute(sql,parameters):
        yield row[0]


def choices(db, person):
    """Return only distinct choices, keeping the newest snapshot label per ID."""
    db.create_function("utc_key", 1, utc_key, deterministic=True)
    routines, exercises = {}, {}
    for row in db.execute(
        """SELECT s.routine_id,s.routine_name,e.exercise_id,e.name
           FROM workout_sessions s JOIN workout_entries e
             ON e.session_id=s.id AND e.person_id=s.person_id
           WHERE s.person_id=? AND s.status='completed'
           ORDER BY s.workout_date DESC,utc_key(s.occurred_at) DESC,
                    s.finished_at DESC,s.id DESC,e.position""",
        (person,),
    ):
        routines.setdefault(row[0], row[1])
        exercises.setdefault(row[2], row[3])
    return routines, exercises


def previous_ids(db, person, parent, entry):
    """Find the latest compatible occurrence and the latest with a completed set.

    A skipped session may be followed by many more skips. Return at most two
    identities for loading, regardless of how many workouts were skipped.
    A dormant lifetime basis does not change a non-weighted measurement.
    """
    db.create_function("utc_key", 1, utc_key, deterministic=True)
    query = """
        SELECT s.id, e.id, EXISTS (
            SELECT 1 FROM workout_sets t
            WHERE t.entry_id=e.id AND t.status='completed'
        ) AS performed
        FROM workout_sessions s JOIN workout_entries e
          ON e.session_id=s.id AND e.person_id=s.person_id
        WHERE s.person_id=:person AND s.status='completed' AND s.id!=:current
          AND e.exercise_id=:exercise AND e.capabilities=:caps AND e.unit IS :unit
          AND ((e.capabilities & 1)=0 OR e.weight_basis=:basis)
          AND CASE WHEN s.occurred_at IS NULL THEN s.workout_date<=:day
                   ELSE utc_key(s.occurred_at)<:start END
        ORDER BY s.workout_date DESC, utc_key(s.occurred_at) DESC,
                 s.finished_at DESC, s.id DESC, e.position DESC
    """
    params = dict(person=person, current=parent["id"], exercise=entry["exercise_id"],
                  caps=entry["capabilities"], unit=entry["unit"], basis=entry["weight_basis"],
                  day=parent["workout_date"], start=utc_key(parent["started_at"]))
    latest = None
    for session_id, entry_id, performed in db.execute(query, params):
        occurrence = (session_id, entry_id)
        if latest is None:
            latest = occurrence
        if performed:
            return latest, occurrence
    return latest, None
