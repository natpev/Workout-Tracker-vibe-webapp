# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Workout rules called by routes inside an owned, locked SQLite transaction.

Browser -> Flask -> these services -> SQLite. Starts copy complete snapshots;
updates require the last revision; finish saves pending input and status in the
same transaction. Callers own commit/rollback, so failed changes never erase a
previously saved draft. Actual values are integers or SQL NULL, never floats.
"""

from datetime import datetime, timezone
from pathlib import Path
import re
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import catalog
from .storage import StorageError

MAX_INTEGER = 9223372036854775807


class RevisionConflict(catalog.ValidationError):
    """Another browser saved first; the stale page must reload before writing."""


class AllSkipped(catalog.ValidationError):
    """An entirely skipped workout needs an additional explicit acknowledgment."""


def configured_timezone(value=None):
    """Use explicit IANA config or the server's local zone, with UTC fallback.

    Linux /etc/timezone or /etc/localtime supplies a stable zone name including
    DST rules. Do not infer the household server's zone from a browser's zone.
    """
    if not value:
        local = Path('/etc/localtime').resolve().as_posix()
        if '/zoneinfo/' in local:
            value = local.split('/zoneinfo/', 1)[1]
        elif Path('/etc/timezone').is_file():
            value = Path('/etc/timezone').read_text().strip()
        else:
            value = 'UTC'
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, TypeError) as error:
        raise StorageError("WORKOUT_TIMEZONE must name an installed IANA timezone.") from error
    return value


def now():
    """Return an aware UTC instant; tests may freeze this without real data."""
    return datetime.now(timezone.utc)


def field(values, name):
    """Accept bounded plain strings from form/JSON data, never implicit coercion."""
    result = values.get(name, '')
    if not isinstance(result, str) or len(result) > 100:
        raise catalog.ValidationError(f"Invalid {name} input.")
    return result.strip()


def weight_tenths(value):
    """Convert exact decimal pounds to tenths by truncation; blank is SQL NULL."""
    if value == '':
        return None
    if not re.fullmatch(r'(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)', value):
        raise catalog.ValidationError("Enter a nonnegative weight in pounds.")
    whole, _, fraction = value.partition('.')
    result = int(whole or '0') * 10 + int((fraction + '0')[0])
    if result > MAX_INTEGER:
        raise catalog.ValidationError("Weight exceeds the supported integer-tenths storage limit.")
    return result


def duration_seconds(minutes, seconds):
    """Normalize optional minute/second parts while preserving two-blank skips."""
    from .durations import parse_duration
    try:return parse_duration(minutes,seconds,MAX_INTEGER)
    except ValueError as error:raise catalog.ValidationError(str(error)) from error


class MeasurementError(catalog.ValidationError):
    """Expose safe field messages while leaving invalid pairs uncommitted."""
    def __init__(self, fields):
        """Carry input names for live and historical inline error rendering."""
        self.fields = fields
        super().__init__(' '.join(dict.fromkeys(fields.values())))


def measurement(entry, values):
    """Validate retained legacy actuals; new capability results use measurements.py.

    A half-entered pair remains visible in the browser but cannot be committed
    as performed or skipped. No historical/default measurement is substituted.
    """
    kind = entry['measurement_type']; errors = {}; weight = duration = None
    if kind in ('weight','weight_duration'):
        try:weight = weight_tenths(field(values,'weight'))
        except catalog.ValidationError as error:errors['weight'] = str(error)
    if kind in ('time','weight_duration'):
        try:duration = duration_seconds(field(values,'minutes'),field(values,'seconds'))
        except catalog.ValidationError as error:
            errors.update(minutes=str(error),seconds=str(error))
    if kind == 'weight_duration' and (weight is None) != (duration is None):
        message = 'Enter both weight and a positive duration, or leave both blank to skip.'
        if weight is None:errors.setdefault('weight',message)
        if duration is None:
            errors.setdefault('minutes',message);errors.setdefault('seconds',message)
    flag = field(values,'increase')
    if flag not in ('','0','1'):errors['increase'] = 'Invalid increase recommendation.'
    if errors:raise MeasurementError(errors)
    increase = None if weight is None and duration is None else int(flag == '1')
    return weight,duration,increase


def active(db, person_id):
    """Find this person's one draft; the unique partial index is the final guard."""
    return db.execute("SELECT * FROM workout_sessions WHERE person_id=? AND status='draft'", (person_id,)).fetchone()


def session(db, person_id, session_id):
    """Read owned sessions even if a person was archived; never cross owners."""
    catalog.person(db, person_id, archived=True)
    row = db.execute("SELECT * FROM workout_sessions WHERE id=? AND person_id=?", (session_id, person_id)).fetchone()
    if row is None:
        raise catalog.MissingRecord("Workout not found for this person.")
    return row


def entries(db, person_id, session_id):
    """Read the whole ordered snapshot and verify no exercises are missing."""
    parent = session(db, person_id, session_id)
    if db.execute("PRAGMA user_version").fetchone()[0] == 16:
        from .native_history import read
        return read(db,person_id,session_id,parent["status"])[1]
    rows = db.execute("SELECT * FROM workout_entries WHERE session_id=? AND person_id=? ORDER BY position",
                      (session_id, person_id)).fetchall()
    if len(rows) != parent['entry_count'] or [r['position'] for r in rows] != list(range(len(rows))):
        raise StorageError("Workout snapshot consistency verification failed.")
    from .repetitions import decode
    result=[decode(row,partial=parent['status']!='completed') for row in rows]
    if db.execute('PRAGMA user_version').fetchone()[0]>=11 and parent['status']=='draft':
        for row in result:
            if row['measurement_type']=='weight' and row.get('actual_reps') is None:
                row['actual_reps']=[None]*row['target_sets']
    from .measurements import read
    return [read(db,row) for row in result]


def start(db, person_id, routine_id, zone):
    """Start once, copying every configuration with blank actual measurements.

    A retry or second start while a draft exists returns that same draft for
    explicit resume/discard. No routine edit can later change copied fields.
    """
    catalog.person(db, person_id)
    routine = catalog.routine(db, person_id, routine_id)
    existing = active(db, person_id)
    if existing:
        return existing['id'], False
    if db.execute("PRAGMA user_version").fetchone()[0] == 16:
        from .native_history import snapshot
        return snapshot(db,person_id,routine_id,zone),True
    rows = db.execute("SELECT re.*,e.name FROM routine_exercises re JOIN exercises e ON e.id=re.exercise_id "
                      "WHERE re.routine_id=? ORDER BY re.position", (routine_id,)).fetchall()
    if not rows:
        raise catalog.ValidationError("Add at least one exercise before starting this routine.")
    stamp = now()
    identity = uuid4().hex
    db.execute("INSERT INTO workout_sessions(id,person_id,routine_id,routine_name,timezone,workout_date,"
               "started_at,updated_at,entry_count) VALUES (?,?,?,?,?,?,?,?,?)",
               (identity, person_id, routine_id, routine['name'], zone, stamp.astimezone(ZoneInfo(zone)).date().isoformat(),
                stamp.isoformat(), stamp.isoformat(), len(rows)))
    modern=db.execute('PRAGMA user_version').fetchone()[0]>=9
    for position, row in enumerate(rows):
        unified=db.execute('PRAGMA user_version').fetchone()[0]>=13
        if unified:
            from .measurements import mask,configuration
            row=dict(row);row['capabilities']=mask(row)
            configured=configuration(catalog.default_values(row))
            row.update(zip(('measurement_type','target_sets','target_reps','target_duration_seconds','unit','weight_meaning','notes'),configured))
        columns="id,session_id,person_id,exercise_id,name,position,measurement_type,target_sets,target_reps,target_duration_seconds,unit,weight_meaning,notes"
        values=(uuid4().hex,identity,person_id,row['exercise_id'],row['name'],position,row['measurement_type'],row['target_sets'],row['target_reps'],row['target_duration_seconds'],row['unit'],row['weight_meaning'],row['notes'])
        if modern:columns+=",weight_basis";values+= ('not_configured' if row['measurement_type']=='time' else row['weight_basis'],)
        if db.execute('PRAGMA user_version').fetchone()[0]>=10 and row['measurement_type']=='weight':
            from .repetitions import encode
            actual=[None if db.execute('PRAGMA user_version').fetchone()[0]>=11 else row['target_reps']]*row['target_sets']
            columns+=',actual_reps_json';values+=(encode(actual),)
        if db.execute('PRAGMA user_version').fetchone()[0]>=11:
            columns+=',reps_required';values+=(int(row['measurement_type']=='weight'),)
        if unified:
            columns+=',capabilities';values+=(row['capabilities'],)
        db.execute(f"INSERT INTO workout_entries({columns}) VALUES ({','.join('?' for _ in values)})",values)
        if unified:
            from .measurements import insert_sets
            insert_sets(db,values[0],[dict(status='incomplete',actual_reps=None,actual_duration_seconds=None) for _ in range(row['target_sets'])])
    return identity, True


def revision(parent, value):
    """Reject stale tabs before writes; revisions advance only on committed saves."""
    if not isinstance(value, str) or not re.fullmatch('[0-9]{1,19}', value) or int(value) != parent['revision']:
        raise RevisionConflict("This workout changed in another tab. Reload before saving; your unsaved input is still visible.")


def update(db, person_id, session_id, values, *, completing=False):
    """Persist actuals and a Next-only navigation checkpoint with revision protection."""
    parent = session(db, person_id, session_id)
    if parent['status'] != 'draft':
        raise RevisionConflict("This workout is no longer a draft. Reload to view its final state.")
    revision(parent, field(values, 'revision'))
    rows = entries(db, person_id, session_id)
    entry_id = field(values, 'entry_id')
    current = next((row for row in rows if row['id'] == entry_id), None)
    if current is None:
        raise catalog.MissingRecord("Workout exercise not found in this person's snapshot.")
    position = catalog.integer(field(values, 'current_position'), 'Exercise position', 0, len(rows) - 1)
    action = field(values, 'navigation_action')
    if action not in ('', 'next', 'back', 'jump'):
        raise catalog.ValidationError('Choose a valid workout navigation action.')
    if action == 'next' and position != current['position'] + 1:
        raise catalog.ValidationError('Next must move to the following exercise.')
    if action == 'back' and position != current['position'] - 1:
        raise catalog.ValidationError('Back must move to the previous exercise.')
    # This existing column is the furthest acknowledged Next destination, not
    # a measurement count. Repeated/revisited Next requests cannot count twice.
    checkpoint = max(parent['current_position'], position) if action == 'next' else parent['current_position']
    if current.get('capabilities') is not None:
        from .measurements import parse
        require=completing or (action in ('next','jump') and position>current['position'])
        result=parse(current,values,complete=require,finalize=completing)
        if current['capabilities']==1 and values.get('automatic_sets')=='yes' and db.execute('PRAGMA user_version').fetchone()[0]>=14:
            for index in range(current['target_sets']):
                db.execute('INSERT INTO workout_set_checks VALUES (?,?,?) ON CONFLICT(entry_id,set_index) DO UPDATE SET done=excluded.done',
                           (entry_id,index,int(values.get(f'done_{index}')=='yes')))
        db.execute('UPDATE workout_entries SET actual_weight_tenths_lb=?,increase_next_time=? WHERE id=?',
                   (result['actual_weight_tenths_lb'],result['increase_next_time'],entry_id))
        for index,row in enumerate(result['sets']):
            db.execute('UPDATE workout_sets SET status=?,actual_reps=?,actual_duration_seconds=? WHERE entry_id=? AND set_index=?',
                       (row['status'],row['actual_reps'],row['actual_duration_seconds'],entry_id,index))
        db.execute('UPDATE workout_sessions SET revision=revision+1,current_position=?,updated_at=? WHERE id=? AND person_id=?',
                   (checkpoint,now().isoformat(),session_id,person_id))
        return session(db,person_id,session_id)
    weight, duration, increase = measurement(current, values)
    db.execute("UPDATE workout_entries SET actual_weight_tenths_lb=?,actual_duration_seconds=?,increase_next_time=? "
               "WHERE id=? AND session_id=? AND person_id=?", (weight, duration, increase, entry_id, session_id, person_id))
    if db.execute('PRAGMA user_version').fetchone()[0]>=10:
        from .repetitions import inputs, encode, RepetitionError
        try:
            partial=db.execute('PRAGMA user_version').fetchone()[0]>=11
            require=completing or (action in ('next','jump') and position>current['position'])
            actual=inputs(current,values,partial=partial and not require) if weight is not None else inputs(current,values,partial=True) if partial else None
        except RepetitionError as error:
            raise MeasurementError({f'reps_{error.index}': str(error)}) from error
        db.execute('UPDATE workout_entries SET actual_reps_json=? WHERE id=?',(encode(actual),entry_id))
    db.execute("UPDATE workout_sessions SET revision=revision+1,current_position=?,updated_at=? WHERE id=? AND person_id=?",
               (checkpoint, now().isoformat(), session_id, person_id))
    return session(db, person_id, session_id)


def count_performed(rows):
    """Count non-NULL actual values; explicit zero weight counts, navigation does not."""
    total=0
    for original in rows:
        row=dict(original)
        if row.get('capabilities') is not None:
            total+=any(r['status']=='completed' for r in row['sets'])
        else:
            total+=(row['actual_weight_tenths_lb'] is not None or row['actual_duration_seconds'] is not None) and not (isinstance(row.get('actual_reps'),list) and None in row['actual_reps'])
    return total


def finish(db, person_id, session_id, values):
    """Atomically persist pending input and complete once, retaining every NULL row.

    Completed retry requests return the existing confirmation without another
    session or write. Stale or invalid pending data roll back as a whole.
    """
    parent = session(db, person_id, session_id)
    if parent['status'] == 'completed':
        return parent
    parent = update(db, person_id, session_id, values,completing=True)
    rows = entries(db, person_id, session_id)
    if values.get('automatic_sets')=='yes':
        from .measurements import finalize_draft
        for row in rows:
            if row.get('capabilities') is not None:
                finalize_draft(db,row)
        rows = entries(db,person_id,session_id)
    for row in rows:
        if row.get('capabilities') is not None:
            from .measurements import validate
            validate(row,row['actual_weight_tenths_lb'],row['sets'],complete=True)
    if count_performed(rows) == 0 and values.get('confirm_all_skipped') != 'yes':
        raise AllSkipped("Confirm that you want to save an entirely skipped workout.")
    if db.execute('PRAGMA user_version').fetchone()[0] == 16:
        from .native_history import complete
        complete(db,person_id,session_id,"draft")
        return session(db,person_id,session_id)
    if db.execute('PRAGMA user_version').fetchone()[0]>=10:
        from .repetitions import encode
        for row in rows:
            if row.get('capabilities') is not None:
                from .measurements import validate
                validate(row,row['actual_weight_tenths_lb'],row['sets'],complete=True)
                continue
            actual=row.get('actual_reps')
            if row['measurement_type']=='weight' and row['actual_weight_tenths_lb'] is not None:
                if db.execute('PRAGMA user_version').fetchone()[0]>=11:
                    if actual is None or None in actual:
                        missing=1 if actual is None else actual.index(None)+1
                        raise MeasurementError({'actual_reps':f"{row['name']}: enter actual repetitions for Set {missing}."})
                elif actual is None:actual=[row['target_reps']]*row['target_sets']
            if row['actual_weight_tenths_lb'] is None:
                actual=None
            db.execute('UPDATE workout_entries SET actual_reps_json=? WHERE id=?',(encode(actual),row['id']))
    stamp = now().isoformat()
    db.execute("UPDATE workout_sessions SET status='completed',finished_at=?,updated_at=? WHERE id=? AND person_id=?",
               (stamp, stamp, session_id, person_id))
    if db.execute("PRAGMA user_version").fetchone()[0] >= 15:
        from .normalized_history import refresh
        refresh(db, person_id, session_id)
    return session(db, person_id, session_id)


def discard(db, person_id, session_id, values):
    """Discard only an active draft after acknowledgment and a matching revision."""
    parent = session(db, person_id, session_id)
    if parent['status'] != 'draft':
        raise RevisionConflict("Only an unfinished workout may be discarded.")
    revision(parent, field(values, 'revision'))
    if values.get('confirm') != 'yes':
        raise catalog.ValidationError("Acknowledge the discard warning before choosing OK.")
    if db.execute("PRAGMA user_version").fetchone()[0] == 16:
        from .deletions import capability
        from .native_audit import verify, after_deletion
        with capability(db):
            archived = db.execute("SELECT 1 FROM migration_evidence WHERE kind='draft' AND source_id=?", (session_id,)).fetchone()
            if archived:
                verify(db)
            db.execute("DELETE FROM migration_evidence WHERE kind='draft' AND source_id=?",(session_id,))
            if archived:
                after_deletion(db)
            db.execute("DELETE FROM workout_entries WHERE session_id=?",(session_id,))
            db.execute("DELETE FROM workout_sessions WHERE id=? AND person_id=? AND status='draft'",(session_id,person_id))
        return
    stamp = now().isoformat()
    db.execute("UPDATE workout_sessions SET status='discarded',discarded_at=?,updated_at=?,revision=revision+1 "
               "WHERE id=? AND person_id=?", (stamp, stamp, session_id, person_id))


def previous(db, person_id, parent, entry):
    """Find comparable completed entries only, before this session's start.

    Permanent exercise ID, type, unit and weight meaning prevent pounds/time or
    cross-person comparisons. An immediately previous skip and last performed
    result are kept separate; previous values never become today's defaults.
    """
    if db.execute('PRAGMA user_version').fetchone()[0] >= 4:
        from .history import previous_comparable
        return previous_comparable(db, person_id, parent, entry)
    rows = db.execute("SELECT e.*,s.workout_date,s.started_at FROM workout_entries e "
                      "JOIN workout_sessions s ON s.id=e.session_id WHERE e.person_id=? AND e.exercise_id=? "
                      "AND e.measurement_type=? AND e.unit IS ? AND e.weight_meaning=? AND s.status='completed' "
                      "AND s.started_at < ? ORDER BY s.started_at DESC,s.id DESC,e.position DESC",
                      (person_id, entry['exercise_id'], entry['measurement_type'], entry['unit'],
                       entry['weight_meaning'], parent['started_at'])).fetchall()
    return (rows[0] if rows else None,
            next((row for row in rows if count_performed([row])), None))


def display_measurement(entry):
    """Format exact stored integers for the browser, including zero and skips."""
    if entry is None:
        return 'No previous performance'
    if ('capabilities' in entry.keys() and entry['capabilities'] is not None) or 'sets' in entry.keys():
        parts=[]
        if entry['actual_weight_tenths_lb'] is not None:
            weight=entry['actual_weight_tenths_lb'];parts.append(f'{weight//10}.{weight%10} lb')
        for index,row in enumerate(entry['sets']):
            value='Skipped' if row['status']=='skipped' else 'Not recorded' if row['status']=='incomplete' else 'Completed'
            if row['status']=='completed':
                readings=[]
                if row['actual_reps'] is not None:readings.append(str(row['actual_reps'])+' reps')
                if row['actual_duration_seconds'] is not None:
                    duration=row['actual_duration_seconds'];readings.append(f'{duration//60}:{duration%60:02d}')
                value=' · '.join(readings) or 'Completed'
            parts.append(f'Set {index+1}: {value}')
        if entry.get("legacy_duration_seconds") is not None:
            duration = entry["legacy_duration_seconds"]
            parts.append(f"Recorded duration: {duration//60}:{duration%60:02d}")
        return '; '.join(parts)
    weight, duration = entry['actual_weight_tenths_lb'], entry['actual_duration_seconds']
    if weight is not None and duration is not None:
        meaning = entry['weight_meaning'] if 'weight_meaning' in entry.keys() else ''
        return f"{weight // 10}.{weight % 10} lb{(' ' + meaning) if meaning else ''} · {duration // 60}:{duration % 60:02d}"
    if weight is not None:
        return f"{weight // 10}.{weight % 10} lb"
    if duration is not None:
        return f"{duration // 60:02d}:{duration % 60:02d}"
    return 'Skipped'


def performance_status(entry):
    """Describe the last session separately from the last genuine performed result."""
    if entry is None:
        return 'No previous session'
    entry=dict(entry)
    if entry.get('capabilities') is not None:
        completed=sum(row['status']=='completed' for row in entry['sets'])
        return 'Skipped' if completed==0 else 'Completed' if completed==len(entry['sets']) else 'Partially completed'
    return 'Completed' if count_performed([entry]) else 'Skipped'


def latest_measurement(entry):
    """Compact actual performance, retaining unknown or skipped set positions."""
    if entry is None:
        return "No previous performance"
    # Pre-registry compatibility readers return sqlite.Row; modern readers use dicts.
    entry = dict(entry)
    parts = []
    weight = entry["actual_weight_tenths_lb"]
    if weight is not None:
        from .csv_export import weight as formatted_weight
        parts.append(formatted_weight(weight) + " lbs")
    sets = entry.get("sets")
    if sets is not None:
        if entry["capabilities"] & 2:
            parts.append("Reps: " + "-".join(
                str(row["actual_reps"]) if row["status"] == "completed" and row["actual_reps"] is not None
                else "Skipped" if row["status"] == "skipped" else "?" for row in sets))
        if entry["capabilities"] & 4:
            from .csv_export import duration
            recorded = entry.get("legacy_duration_seconds")
            if recorded is not None and entry.get("prefer_legacy_duration", True):
                parts.append("Time: " + duration(recorded))
            else:
                parts.append("Time: " + " / ".join(
                    duration(row["actual_duration_seconds"]) if row["status"] == "completed" and row["actual_duration_seconds"] is not None
                    else "Skipped" if row["status"] == "skipped" else "?" for row in sets))
    else:
        actual = entry.get("actual_reps")
        if actual is not None:
            parts.append("Reps: " + "-".join(str(value) for value in actual))
        if entry["actual_duration_seconds"] is not None:
            from .csv_export import duration
            parts.append("Time: " + duration(entry["actual_duration_seconds"]))
    return " - ".join(parts) or "No previous performance"
