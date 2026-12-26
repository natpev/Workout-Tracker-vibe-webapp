# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Confirmed LAN hard deletion inside one caller-owned, locked SQLite transaction.

Browser confirmation -> CSRF-protected routes -> impact fingerprint -> this service.
The deletion capability is connection-local and reset in finally. The caller's
transaction rolls back every row/JSON change on failure. Backups are not changed.
"""
from contextlib import contextmanager
import hashlib
from . import TARGET_SCHEMA_VERSION, catalog as c, workouts as w
from .storage import StorageError


def require_current(db):
    """Refuse deletion against retained schemas; never migrate as a side effect."""
    if db.execute('PRAGMA user_version').fetchone()[0] != TARGET_SCHEMA_VERSION:
        raise c.ValidationError('Permanent deletion requires an explicit database upgrade.')


@contextmanager
def capability(db):
    """Permit only this connection's deliberate transaction to reconcile protections."""
    require_current(db)
    db.create_function('deletion_in_progress', 0, lambda: 1)
    try: yield
    finally: db.create_function('deletion_in_progress', 0, lambda: 0)


def fingerprint(db, kind, identity, person_id):
    """Bind review to the exact target, configuration, snapshots and audit state.

    Keep the existing conservative household scope for shared workouts. Removing
    an entry can also rewrite positions and correction projections on mixed rows.
    Stream rows in stable order so a long history need not fit in memory twice.
    """
    names = (
        "people", "exercises", "routines", "routine_exercises", "exercise_defaults",
        "exercise_icons", "workout_sessions", "workout_entries", "workout_sets",
        "workout_set_checks", "workout_corrections", "basis_transitions",
        "basis_assignments", "ego_lifts", "ego_lift_audit", "migration_evidence",
    )
    digest = hashlib.sha256(repr((TARGET_SCHEMA_VERSION, kind, identity, person_id)).encode())
    for table in names:
        digest.update(table.encode())
        for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid"):
            digest.update(repr(tuple(row)).encode())
    return digest.hexdigest()


def impact(db, kind, identity, person_id):
    """Return global deletion impact counts and the exact review revision."""
    require_current(db); c.person(db,person_id)
    if kind=='routine':
        row=db.execute('SELECT * FROM routines WHERE id=? AND person_id=?',(identity,person_id)).fetchone()
        if row is None: raise c.MissingRecord('Routine no longer exists.')
        blocked=db.execute("SELECT 1 FROM workout_sessions WHERE routine_id=? AND status='draft'",(identity,)).fetchone()
        return dict(name=row['name'],people=1,routines=1,entries=0,blocked=bool(blocked),revision=fingerprint(db, kind, identity, person_id))
    row=db.execute('SELECT * FROM exercises WHERE id=?',(identity,)).fetchone()
    if row is None: raise c.MissingRecord('Exercise no longer exists.')
    owners=set();routines=set()
    for re in db.execute('SELECT person_id,routine_id FROM routine_exercises WHERE exercise_id=?',(identity,)):
        owners.add(re['person_id']);routines.add(re['routine_id'])
    counts = {}
    for table in ("workout_entries", "ego_lifts"):
        counts[table] = 0
        for owner, total in db.execute(
            f"SELECT person_id,count(*) FROM {table} WHERE exercise_id=? GROUP BY person_id",
            (identity,),
        ):
            counts[table] += total
            owners.add(owner)
    blocked=db.execute("SELECT 1 FROM workout_entries e JOIN workout_sessions s ON s.id=e.session_id WHERE e.exercise_id=? AND s.status='draft'",(identity,)).fetchone()
    return dict(name=row['name'],people=len(owners),routines=len(routines),entries=counts['workout_entries'],ego_count=counts['ego_lifts'],blocked=bool(blocked),revision=fingerprint(db, kind, identity, person_id))


def confirm(db,kind,identity,person_id,values):
    """Require typed phrase, acknowledgment and fresh impact."""
    current=impact(db,kind,identity,person_id)
    if current['blocked']:
        raise c.ValidationError('An active workout draft uses this record. Finish or discard that draft through its existing workflow, then review deletion again.')
    if values.get('confirm')!='yes' or values.get('phrase') not in ('DELETE',current['name']):
        raise c.ValidationError('Acknowledge deletion and type DELETE or the exact name.')
    if values.get('revision')!=current['revision']:
        raise w.RevisionConflict('Data changed after the deletion preview. Review the current impact again.')
    return current


def reorder(db,table,column,identity):
    """Close position gaps in ascending order without temporary UNIQUE collisions."""
    for position,row in enumerate(db.execute(f'SELECT id FROM {table} WHERE {column}=? ORDER BY position',(identity,)).fetchall()):
        db.execute(f'UPDATE {table} SET position=? WHERE id=?',(position,row['id']))


def delete_routine(db,person_id,identity,values):
    """Delete configurations/definition, preserving global exercises and all snapshots."""
    confirm(db,'routine',identity,person_id,values)
    db.execute('DELETE FROM routine_exercises WHERE routine_id=?',(identity,))
    db.execute('DELETE FROM routines WHERE id=? AND person_id=?',(identity,person_id))
    if db.execute('PRAGMA foreign_key_check').fetchall(): raise StorageError('Deletion foreign key validation failed.')
    from .maintenance import logical_check_connection
    logical_check_connection(db,TARGET_SCHEMA_VERSION)


def delete_exercise(db,person_id,identity,values):
    """Erase one global identity and only its routine/history/correction components.

    The dedicated deletion capability covers the smallest possible scope.
    Reconcile affected audits and verify the result before the caller commits.
    """
    from . import native_history
    from .native_deletion import remove

    confirm(db, "exercise", identity, person_id, values)
    native_history.validate(db)
    with capability(db):
        db.execute("""DELETE FROM migration_evidence WHERE kind='ego_audit' AND source_id IN
            (SELECT a.id FROM ego_lift_audit a JOIN ego_lifts e ON e.id=a.lift_id WHERE e.exercise_id=?)""",
            (identity,))
        db.execute("DELETE FROM ego_lift_audit WHERE lift_id IN (SELECT id FROM ego_lifts WHERE exercise_id=?)", (identity,))
        db.execute("DELETE FROM ego_lifts WHERE exercise_id=?", (identity,))
        routines = db.execute("SELECT DISTINCT routine_id FROM routine_exercises WHERE exercise_id=?", (identity,)).fetchall()
        db.execute("DELETE FROM routine_exercises WHERE exercise_id=?", (identity,))
        for routine, in routines:
            reorder(db, "routine_exercises", "routine_id", routine)
        remove(db, identity)
