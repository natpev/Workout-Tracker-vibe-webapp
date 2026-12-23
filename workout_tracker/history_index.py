# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Read only ordering keys and filter labels under the existing session lock.

Both live and manual workouts keep immutable identities and names. A correction
can change their date and time (including clearing a known time). Use the latest
revision to find page IDs, then let history.effective validate the complete
selected results, including set corrections and the historical basis overlay.
"""

from datetime import datetime, timezone
import sqlite3

from .storage import StorageError


def utc_key(value):
    """Compare full instants across offsets/folds without rounding microseconds."""
    if not value:
        return ""
    return (
        datetime.fromisoformat(value)
        .astimezone(timezone.utc)
        .isoformat(timespec="microseconds")
    )


# UNIQUE(workout_id, revision) lets SQLite seek directly to each newest audit.
# CASE (not coalesce) preserves a deliberately corrected unknown time.
_TIMELINE = """
WITH snapshots AS (
    SELECT id, routine_id, routine_name, workout_date, started_at AS occurred_at,
           finished_at AS entered_at
    FROM workout_sessions WHERE person_id=:person AND status='completed'
    UNION ALL
    SELECT id, routine_id, routine_name, workout_date, occurred_at, entered_at
    FROM historical_workouts WHERE person_id=:person
), timeline AS {hint} (
    SELECT s.id, s.routine_id, s.routine_name, s.entered_at,
           CASE WHEN c.id IS NULL THEN s.workout_date
                ELSE json_extract(c.after_json, '$.workout_date') END AS day,
           utc_key(CASE WHEN c.id IS NULL THEN s.occurred_at
                        ELSE json_extract(c.after_json, '$.occurred_at') END) AS instant
    FROM snapshots s
    LEFT JOIN workout_corrections c ON c.rowid = (
        SELECT rowid FROM workout_corrections
        WHERE workout_id=s.id AND person_id=:person
        ORDER BY revision DESC LIMIT 1
    )
)
"""
_ORDER = "day DESC, instant DESC, entered_at DESC, id DESC"


def ordered_ids(
    db, person, *, start="", end="", routine="", exercise="", limit=-1, offset=0
):
    """Page by effective occurrence, or stream candidates for last performance."""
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
    if db.execute("PRAGMA user_version").fetchone()[0] == 16:
        sql = """SELECT id FROM workout_sessions WHERE person_id=:person AND status='completed'
                 AND (:start='' OR workout_date>=:start) AND (:end='' OR workout_date<=:end)
                 AND (:routine='' OR routine_id=:routine)
                 AND (:exercise='' OR id IN (SELECT session_id FROM workout_entries
                     WHERE person_id=:person AND exercise_id=:exercise))
                 ORDER BY workout_date DESC, utc_key(occurred_at) DESC, finished_at DESC,id DESC
                 LIMIT :limit OFFSET :offset"""
        for row in db.execute(sql,parameters):
            yield row[0]
        return
    query = (
        _TIMELINE.format(hint="")
        + """
        SELECT id FROM timeline
        WHERE (:start='' OR day>=:start) AND (:end='' OR day<=:end)
          AND (:routine='' OR routine_id=:routine)
          AND (:exercise='' OR id IN (
              SELECT session_id FROM workout_entries WHERE person_id=:person AND exercise_id=:exercise
              UNION ALL
              SELECT session_id FROM historical_entries WHERE person_id=:person AND exercise_id=:exercise
          ))
        ORDER BY """
        + _ORDER
        + " LIMIT :limit OFFSET :offset"
    )
    try:
        for row in db.execute(query, parameters):
            yield row[0]
    except sqlite3.DatabaseError as error:
        raise StorageError("Cannot read corrected workout chronology.") from error


def choices(db, person):
    """Return only distinct choices, keeping the newest snapshot label per ID."""
    db.create_function("utc_key", 1, utc_key, deterministic=True)
    if db.execute("PRAGMA user_version").fetchone()[0] == 16:
        routines, exercises = {}, {}
        for row in db.execute("""SELECT s.routine_id,s.routine_name,e.exercise_id,e.name
                FROM workout_sessions s JOIN workout_entries e ON e.session_id=s.id
                WHERE s.person_id=? AND s.status='completed'
                ORDER BY s.workout_date DESC,utc_key(s.occurred_at) DESC,s.finished_at DESC,s.id DESC,e.position""",(person,)):
            routines.setdefault(row[0],row[1])
            exercises.setdefault(row[2],row[3])
        return routines,exercises
    query = (
        # The three label projections share this result. Compute correction
        # dates once per workout rather than repeating the lookup per entry.
        _TIMELINE.format(hint="MATERIALIZED")
        + """, labels AS (
        SELECT id, day, instant, entered_at, 0 AS position, 'routine' AS kind,
               routine_id AS identity, routine_name AS name FROM timeline
        UNION ALL
        SELECT t.id, day, instant, entered_at, e.position, 'exercise', e.exercise_id, e.name
        FROM timeline t JOIN workout_entries e ON e.session_id=t.id WHERE e.person_id=:person
        UNION ALL
        SELECT t.id, day, instant, entered_at, e.position, 'exercise', e.exercise_id, e.name
        FROM timeline t JOIN historical_entries e ON e.session_id=t.id WHERE e.person_id=:person
    ), ranked AS (
        SELECT *, row_number() OVER (PARTITION BY kind, identity ORDER BY
    """
        + _ORDER
        + """, position) AS rank FROM labels
    )
    SELECT kind, identity, name FROM ranked WHERE rank=1 ORDER BY """
        + _ORDER
        + ", position"
    )
    result = {"routine": {}, "exercise": {}}
    try:
        for kind, identity, name in db.execute(query, {"person": person}):
            result[kind][identity] = name
    except sqlite3.DatabaseError as error:
        raise StorageError("Cannot read historical filter choices.") from error
    return result["routine"], result["exercise"]
