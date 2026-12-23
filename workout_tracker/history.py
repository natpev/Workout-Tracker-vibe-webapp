# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""History services called by routes with an existing locked SQLite connection.

Completed Phase 3 records remain immutable. Historical records and correction
revisions are appended separately; all readers apply the latest correction in
memory. Actual occurrence and entry timestamps are distinct. Chart series use
permanent exercise/type/unit/meaning keys and never replace NULL with zero.
"""

from datetime import date, datetime, time, timezone
import json
import re
from uuid import uuid4
from zoneinfo import ZoneInfo

from . import catalog as c, workouts as w
from .storage import StorageError
from . import history_index, native_history as native


def canonical(db):
    return db.execute("PRAGMA user_version").fetchone()[0] == 16


def schema4(db):
    """Require explicit schema 4 without automatically upgrading existing storage."""
    if db.execute('PRAGMA user_version').fetchone()[0] < 4:
        raise StorageError('History requires an explicit target-4 migration.')


def json_text(value):
    """Serialize exact integers and NULLs deterministically for audit comparisons."""
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)


def parse_date(value):
    """Validate canonical ISO calendar dates from untrusted browser fields."""
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',value):
        raise c.ValidationError('Choose a valid workout date.')
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise c.ValidationError('Choose a valid workout date.') from error


def occurrence(day, clock, zone, fold=''):
    """Validate a past local date and optional time; never invent an unknown time.

    DST gaps are rejected. Repeated-hour times require an explicit earlier/later
    choice. Return local date/time plus an aware UTC instant only when known.
    """
    chosen=parse_date(day);local_now=w.now().astimezone(ZoneInfo(zone))
    if chosen>local_now.date():
        raise c.ValidationError('Workout date cannot be in the future.')
    if not clock:
        return day,None,None
    if not re.fullmatch(r'[0-9]{2}:[0-9]{2}(?::[0-9]{2})?',clock):
        raise c.ValidationError('Enter a valid time, or leave it blank if unknown.')
    try:
        naive=datetime.combine(chosen,time.fromisoformat(clock))
    except ValueError as error:
        raise c.ValidationError('Enter a valid workout time.') from error
    z=ZoneInfo(zone)
    candidates=[]
    for f in (0,1):
        candidate=naive.replace(tzinfo=z,fold=f)
        if candidate.astimezone(timezone.utc).astimezone(z).replace(tzinfo=None)==naive:
            candidates.append(candidate)
    if not candidates:
        raise c.ValidationError('That local time does not exist because clocks changed. Choose another time.')
    ambiguous=len({item.utcoffset() for item in candidates})>1
    if ambiguous and fold not in ('0','1'):
        raise c.ValidationError('This time occurred twice. Choose the earlier or later occurrence.')
    stamp=naive.replace(tzinfo=z,fold=int(fold) if ambiguous else 0)
    if stamp.astimezone(timezone.utc)>w.now().astimezone(timezone.utc):
        raise c.ValidationError('Workout time cannot be in the future.')
    return day,stamp.strftime('%H:%M:%S'),stamp.astimezone(timezone.utc).isoformat()


def original(db, person_id, identity):
    """Read one completed source and its snapshotted entries under owner checks."""
    if canonical(db):
        parent, rows = native.read(db,person_id,identity)
        first = db.execute("SELECT before_json FROM workout_corrections WHERE workout_id=? AND revision=1",
                           (identity,)).fetchone()
        if first:
            values = json.loads(first[0])
            native.validate_state(parent,rows,values)
            for row,item in zip(rows,values.pop("entries"),strict=True):
                row.update(item)
            parent.update(values, correction_revision=0)
            parent["workout_time"] = native.clock(parent["occurred_at"],parent["timezone"])
        return parent,rows
    schema4(db);c.person(db,person_id,archived=True)
    parent=db.execute("SELECT * FROM workout_sessions WHERE id=? AND person_id=? AND status='completed'",(identity,person_id)).fetchone()
    if parent:
        parent=dict(parent)
        local=datetime.fromisoformat(parent['started_at']).astimezone(ZoneInfo(parent['timezone']))
        parent.update(source='live',workout_time=local.strftime('%H:%M:%S'),occurred_at=parent['started_at'],entered_at=parent['finished_at'])
        rows=[dict(row) for row in w.entries(db,person_id,identity)]
    else:
        found=db.execute('SELECT * FROM historical_workouts WHERE id=? AND person_id=?',(identity,person_id)).fetchone()
        if not found:
            raise c.MissingRecord('Completed workout not found for this person.')
        parent=dict(found)
        parent.update(source='historical',status='completed',finished_at=parent['entered_at'],started_at=parent['occurred_at'])
        rows=[dict(row) for row in db.execute('SELECT * FROM historical_entries WHERE session_id=? AND person_id=? ORDER BY position',(identity,person_id))]
        if len(rows)!=parent['entry_count'] or [r['position'] for r in rows]!=list(range(len(rows))):
            raise StorageError('Historical snapshot consistency failed.')
        # w.entries already decodes live repetitions and loads live set rows.
        from .repetitions import decode
        from .measurements import read
        rows = [read(db, decode(row), 'historical') for row in rows]
    parent['routine_deleted'] = db.execute('SELECT 1 FROM routines WHERE id=? AND person_id=?',(parent['routine_id'],person_id)).fetchone() is None
    return parent,rows


def value_state(parent, rows):
    """Capture only correctable occurrence/measurement fields, not snapshot metadata."""
    return dict(workout_date=parent['workout_date'],workout_time=parent['workout_time'],occurred_at=parent['occurred_at'],
                entries=[{**{key:row[key] for key in ('id','actual_weight_tenths_lb','actual_duration_seconds','increase_next_time')},
                          **({'normalized':row['normalized']} if 'normalized' in row else {}),
                          **({'sets':row['sets']} if row.get('capabilities') is not None else {'actual_reps':row['actual_reps']} if row.get('actual_reps') is not None else {})} for row in rows])


def validate_state(parent, rows, values, *, allow_normalized=False):
    """Reject malformed audit payloads before chart/history readers use any values.

    Snapshot IDs and fields are fixed. Only bounded integer actual values and
    consistent local date/optional aware time may pass the effective-value layer.
    """
    if set(values)!= {'workout_date','workout_time','occurred_at','entries'} or [r['id'] for r in values['entries']]!=[r['id'] for r in rows]:
        raise ValueError('Correction shape mismatch')
    parse_date(values['workout_date'])
    clock,instant=values['workout_time'],values['occurred_at']
    if (clock is None)!=(instant is None):
        raise ValueError('Correction date/time mismatch')
    if instant is not None:
        parsed=datetime.fromisoformat(instant)
        if parsed.tzinfo is None: raise ValueError('Correction time is not aware')
        local=parsed.astimezone(ZoneInfo(parent['timezone']))
        if local.date().isoformat()!=values['workout_date'] or local.strftime('%H:%M:%S')!=clock:
            raise ValueError('Correction date/time mismatch')
    for row,value in zip(rows,values['entries']):
        if "normalized" in value:
            if not allow_normalized or row.get("capabilities") is not None:
                raise ValueError("Unsupported normalized correction")
            raw = {key: item for key, item in value.items() if key != "normalized"}
            expected = {"id", "actual_weight_tenths_lb", "actual_duration_seconds", "increase_next_time"}
            if set(raw) not in (expected, expected | {"actual_reps"}):
                raise ValueError("Invalid converted correction fields")
            for field, minimum in (("actual_weight_tenths_lb", 0), ("actual_duration_seconds", 1)):
                item = raw[field]
                if item is not None and (type(item) is not int or not minimum <= item <= w.MAX_INTEGER):
                    raise ValueError("Invalid converted scalar")
            if row["measurement_type"] == "weight" and raw["actual_duration_seconds"] is not None:
                raise ValueError("Unexpected duration")
            if row["measurement_type"] == "time" and raw["actual_weight_tenths_lb"] is not None:
                raise ValueError("Unexpected weight")
            from .repetitions import validate as validate_reps
            validate_reps(row, raw.get("actual_reps"))
            from .normalized_history import validate_extension
            validate_extension(dict(row, **raw), value["normalized"])
            performed = any(s["status"] == "completed" for s in value["normalized"]["sets"])
            flag = raw["increase_next_time"]
            if performed and (type(flag) is not int or flag not in (0, 1)):
                raise ValueError("Invalid converted increase flag")
            if not performed and (flag is not None or raw["actual_weight_tenths_lb"] is not None or raw["actual_duration_seconds"] is not None):
                raise ValueError("Skipped converted exercise must retain NULLs")
            continue
        if row.get('capabilities') is not None:
            from .measurements import validate
            expected={'id','actual_weight_tenths_lb','actual_duration_seconds','increase_next_time','sets'}
            if set(value)!=expected or value['actual_duration_seconds'] is not None:raise ValueError('Invalid unified correction shape')
            validate(row,value['actual_weight_tenths_lb'],value['sets'],complete=True)
            performed=any(r['status']=='completed' for r in value['sets'])
            flag=value['increase_next_time']
            if performed and (type(flag) is not int or flag not in (0,1)):raise ValueError('Invalid increase flag')
            if not performed and (flag is not None or value['actual_weight_tenths_lb'] is not None):raise ValueError('Skipped exercise must retain NULLs')
            continue
        if set(value) not in ({'id','actual_weight_tenths_lb','actual_duration_seconds','increase_next_time'}, {'id','actual_weight_tenths_lb','actual_duration_seconds','increase_next_time','actual_reps'}):
            raise ValueError('Correction fields mismatch')
        from .repetitions import validate as validate_reps
        actual=validate_reps(row,value.get('actual_reps'))
        if row.get('reps_required',0) and value['actual_weight_tenths_lb'] is not None and actual is None:
            raise ValueError('Actual repetitions are required for this completed entry')
        if value['actual_weight_tenths_lb'] is None and actual is not None:
            raise ValueError('Skipped actual repetitions must be NULL')
        weight,duration,flag=(value[key] for key in ('actual_weight_tenths_lb','actual_duration_seconds','increase_next_time'))
        if weight is not None and (type(weight) is not int or not 0<=weight<=w.MAX_INTEGER):
            raise ValueError('Invalid audit weight')
        if duration is not None and (type(duration) is not int or not 1<=duration<=w.MAX_INTEGER):
            raise ValueError('Invalid audit duration')
        if row['measurement_type']=='weight' and duration is not None or row['measurement_type']=='time' and weight is not None:
            raise ValueError('Incompatible audit measurement')
        if row['measurement_type']=='weight_duration' and (weight is None)!=(duration is None):
            raise ValueError('Combined audit measurements must both be present or both NULL')
        if weight is None and duration is None:
            if flag is not None: raise ValueError('Skipped audit flag')
        elif type(flag) is not int or flag not in (0,1):
            raise ValueError('Invalid audit flag')


def raw_effective(db, person_id, identity):
    """Overlay latest appended values; original records and immutable fields stay intact."""
    parent,rows=original(db,person_id,identity)
    latest=db.execute('SELECT * FROM workout_corrections WHERE workout_id=? AND person_id=? ORDER BY revision DESC LIMIT 1',(identity,person_id)).fetchone()
    parent['correction_revision']=0
    if latest:
        try:
            values=json.loads(latest['after_json'])
            validate_state(parent,rows,values, allow_normalized=db.execute("PRAGMA user_version").fetchone()[0]>=15)
            for row,measurement in zip(rows,values['entries']):
                row.update(measurement)
                if 'actual_reps_json' in row:
                    row['actual_reps']=measurement.get('actual_reps')
            parent.update({key:values[key] for key in ('workout_date','workout_time','occurred_at')})
            parent['correction_revision']=latest['revision']
        except (ValueError,TypeError,KeyError) as error:
            raise StorageError('Correction audit validation failed.') from error
    from .basis import overlay
    overlay(db,person_id,identity,rows)
    return parent,rows


def effective(db, person_id, identity, *, normalized_rows=None):
    """Read corrected source values, then the durable schema-15 representation."""
    if canonical(db):
        return native.read(db,person_id,identity)
    parent, rows = raw_effective(db, person_id, identity)
    if db.execute("PRAGMA user_version").fetchone()[0] == 15:
        from .normalized_history import apply
        apply(db, parent, rows, normalized_rows)
    return parent, rows


def audit(db, person_id, identity):
    """Read immutable before/after values, ordered by correction sequence."""
    parent, _ = original(db,person_id,identity)
    result=[dict(row, before=json.loads(row['before_json']),after=json.loads(row['after_json']))
            for row in db.execute('SELECT * FROM workout_corrections WHERE person_id=? AND workout_id=? ORDER BY revision',(person_id,identity))]
    from .basis import enabled
    if enabled(db):
        for row in result:
            transitions=[dict(r) for r in db.execute('SELECT a.before_basis,a.after_basis,t.created_at FROM basis_assignments a JOIN basis_transitions t ON t.id=a.transition_id WHERE a.correction_id=?',(row['id'],))]
            if transitions:row['basis_transitions']=transitions
    if canonical(db):
        for audit_row in result:
            for key in ("before","after"):
                item = audit_row[key]
                item["workout_time"] = native.clock(item["occurred_at"], parent["timezone"])
    return result


def chronology(parent):
    """Order by occurrence, not entry time; unknown times sort before known times that day."""
    clock = history_index.utc_key(parent['occurred_at'])
    return parent['workout_date'],clock,parent['entered_at'],parent['id']


def all_completed(db, person_id, *, normalized=True):
    """Unify completed native/manual sources; discarded and active drafts are excluded."""
    schema4(db);c.person(db,person_id,archived=True)
    if canonical(db):
        return native.read(db,person_id)
    identities=[row[0] for row in db.execute("SELECT id FROM workout_sessions WHERE person_id=? AND status='completed' UNION ALL SELECT id FROM historical_workouts WHERE person_id=?",(person_id,person_id))]
    saved = None
    if normalized and db.execute("PRAGMA user_version").fetchone()[0] == 15:
        saved = {}
        for source in ("live", "historical"):
            for result in db.execute(f"SELECT * FROM normalized_{source}_entries WHERE person_id=?", (person_id,)):
                saved.setdefault(result["workout_id"], {})[result["entry_id"]] = result
    return sorted([
        effective(db,person_id,identity,normalized_rows=saved.get(identity,{}) if saved is not None else None)
        if normalized else raw_effective(db,person_id,identity) for identity in identities],
        key=lambda pair:chronology(pair[0]),reverse=True)


def filters(values):
    """Validate date filters once; lexical comparisons are safe for ISO dates."""
    start=values.get('from','');end=values.get('to','')
    if start: parse_date(start)
    if end: parse_date(end)
    if start and end and start>end:
        raise c.ValidationError('Start date must not be after end date.')
    return start,end,values.get('routine',''),values.get('exercise','')


def listing(db, person_id, values, *, completed=None):
    """Filter effective sessions by date, original routine identity and exercise identity."""
    start,end,routine,exercise=filters(values)
    return [(parent,rows) for parent,rows in (all_completed(db,person_id) if completed is None else completed)
            if (not start or parent['workout_date']>=start) and (not end or parent['workout_date']<=end)
            and (not routine or parent['routine_id']==routine)
            and (not exercise or any(row['exercise_id']==exercise for row in rows))]


def choices(db, person_id):
    """Include retained snapshots, even when the original routine was deleted."""
    schema4(db)
    c.person(db, person_id, archived=True)
    return history_index.choices(db, person_id)


def page(db, person_id, values, number):
    """Load at most one page of effective results, with one extra ID for Next."""
    from .pagination import PAGE_SIZE

    schema4(db)
    c.person(db, person_id, archived=True)
    start, end, routine, exercise = filters(values)
    ids = list(history_index.ordered_ids(
        db, person_id, start=start, end=end, routine=routine, exercise=exercise,
        limit=PAGE_SIZE + 1, offset=(number - 1) * PAGE_SIZE,
    ))
    return [effective(db, person_id, identity) for identity in ids[:PAGE_SIZE]], len(ids) > PAGE_SIZE


def find_completed(completed, identity):
    """Reuse a selected person's already-loaded lifetime results on detail pages."""
    for parent, rows in completed:
        if parent["id"] == identity:
            return parent, rows
    raise c.MissingRecord("Completed workout not found for this person.")


def chart_series(db, person_id, values, *, completed=None):
    """Prepare separate series per permanent ID/type/unit/meaning, including zero.

    NULL rows are retained as skipped table records and excluded from numerical
    points and maxima. Target sets never multiply actual performance.
    """
    groups={}
    for parent,rows in reversed(listing(db,person_id,values,completed=completed)):
        for row in rows:
            if values.get('exercise') and row['exercise_id']!=values['exercise']:
                continue
            from .measurement_charts import append_series
            append_series(groups, parent, row)
    for key, series in groups.items():
        counterpart = groups.get((*key[:-1], "time" if key[-1] == "weight" else "weight"))
        series["combined"] = bool(counterpart and (series["paired"] or counterpart["paired"]))
    for series in groups.values():
        points=series['points']
        if not points: continue
        low=min(p['xday'] for p in points);high=max(p['xday'] for p in points)
        target = next(iter(series['targets'])) if len(series['targets'])==1 else None
        top=max(max(p['raw'] for p in points),target or 0) or 1
        series['target_y'] = 220-target/top*180 if target is not None else None
        series['target_label'] = f'{target//60}:{target%60:02d}' if target is not None else None
        for point in points:
            point['x']=130+(point['xday']-low)/(high-low or 1)*530
            point['y']=220-point['raw']/top*180
        series['line']=' '.join(f"{p['x']:.2f},{p['y']:.2f}" for p in points)
        series['top_label']=str(top)+' reps' if series['kind']=='reps' else w.display_measurement({
            'actual_weight_tenths_lb':top if series['kind']=='weight' else None,
            'actual_duration_seconds':top if series['kind']=='time' else None})
    return list(groups.values())


def _day_fraction(clock):
    """Place known clock times within a day; unknown times are labeled as unknown."""
    if not clock: return 0
    parts=[int(part) for part in clock.split(':')]
    return (parts[0]*3600+parts[1]*60+(parts[2] if len(parts)>2 else 0))/86400


def prepare(db, person_id, routine_id, values, zone):
    """Append a fixed routine snapshot for historical review, without creating a draft."""
    schema4(db);routine=c.routine(db,person_id,routine_id)
    day,clock,stamp=occurrence(w.field(values,'workout_date'),w.field(values,'workout_time'),zone,w.field(values,'fold'))
    if canonical(db):
        return native.snapshot(db,person_id,routine_id,zone,(day,stamp))
    rows=[dict(row) for row in db.execute('SELECT re.*,e.name FROM routine_exercises re JOIN exercises e ON e.id=re.exercise_id WHERE re.routine_id=? ORDER BY re.position',(routine_id,))]
    if not rows: raise c.ValidationError('Choose a routine with at least one exercise.')
    if db.execute('PRAGMA user_version').fetchone()[0]>=13:
        from .measurements import mask,configuration
        for row in rows:
            row['capabilities']=mask(row)
            row.update(zip(('measurement_type','target_sets','target_reps','target_duration_seconds','unit','weight_meaning','notes'),configuration(c.default_values(row))))
    for row in rows:
        if row['measurement_type']=='time' and 'weight_basis' in row:row['weight_basis']='not_configured'
    identity=uuid4().hex
    db.execute('INSERT INTO historical_forms VALUES (?,?,?,?,?,?,?,?,?,?)',
               (identity,person_id,routine_id,routine['name'],zone,day,clock,stamp,w.now().isoformat(),json_text(rows)))
    return identity


def prepared(db, person_id, form_id):
    """Read an owned immutable preparation, independent of subsequent routine editing."""
    schema4(db);c.person(db,person_id,archived=True)
    if canonical(db):
        current = w.session(db,person_id,form_id)
        if current["source"] != "historical":
            raise c.MissingRecord("Historical workout not found.")
        return native.read(db,person_id,form_id,current["status"])
    row=db.execute('SELECT * FROM historical_forms WHERE id=? AND person_id=?',(form_id,person_id)).fetchone()
    if row is None: raise c.MissingRecord('Historical form not found for this person.')
    return dict(row),json.loads(row['snapshots_json'])


def measurement_fields(row, values, index):
    """Map indexed historical form names to the live parser's per-set field names."""
    result={key:values.get(f'{key}_{index}','') for key in ('weight','minutes','seconds','increase')}
    for set_index in range(row['target_sets']):
        for field in ('reps','minutes','seconds','status'):
            result[f'{field}_{set_index}']=values.get(f'{field}_{index}_{set_index}','')
    return result


def entered_measurements(rows, values, modern=False):
    """Validate every typed row before any completion/correction SQL is issued."""
    results=[]
    for index,row in enumerate(rows):
        fields=measurement_fields(row,values,index)
        if row.get('capabilities') is not None:
            from .measurements import parse
            result=parse(row,fields,complete=True);result['id']=row['id'];results.append(result);continue
        weight,duration,flag=w.measurement(row,fields)
        result=dict(id=row['id'],actual_weight_tenths_lb=weight,actual_duration_seconds=duration,increase_next_time=flag)
        if modern and row['measurement_type']=='weight' and weight is not None:
            from .repetitions import inputs
            actual=inputs(row,fields,legacy='actual_reps_json' in row and row.get('actual_reps') is None and not row.get('reps_required',0))
            if actual is not None:result['actual_reps']=actual
        results.append(result)
    if not any(any(s['status']=='completed' for s in row['sets']) if 'sets' in row else row['actual_weight_tenths_lb'] is not None or row['actual_duration_seconds'] is not None for row in results) and values.get('confirm_all_skipped')!='yes':
        raise w.AllSkipped('Confirm saving an entirely skipped workout.')
    return results


def complete_historical(db, person_id, form_id, values):
    """Create a complete historical session/entries atomically; retries reuse its ID.

    These tables do not use the one-active-draft index. The routine and original
    workout tables are never changed. The caller commits everything or nothing.
    """
    form,rows=prepared(db,person_id,form_id)
    if canonical(db):
        if form['status'] == 'completed':
            return form_id
        native.save_results(db, entered_measurements(rows,values))
        native.complete(db,person_id,form_id,'preparing')
        return form_id
    existing=db.execute('SELECT id FROM historical_workouts WHERE form_id=? AND person_id=?',(form_id,person_id)).fetchone()
    if existing: return existing[0]
    from .basis import enabled
    modern=enabled(db)
    if modern and any((row['capabilities']&1 if row.get('capabilities') is not None else row['measurement_type']!='time') and row.get('weight_basis','not_configured')=='not_configured' for row in rows):
        raise c.ValidationError('This old historical review lacks Weight Basis. Prepare a new review before saving.')
    measurements=entered_measurements(rows,values,db.execute('PRAGMA user_version').fetchone()[0]>=10)
    identity=uuid4().hex
    db.execute('INSERT INTO historical_workouts VALUES (?,?,?,?,?,?,?,?,?,?,?)',
               (identity,person_id,form['routine_id'],form['routine_name'],form['timezone'],form['workout_date'],form['workout_time'],form['occurred_at'],w.now().isoformat(),form_id,len(rows)))
    for position,(row,result) in enumerate(zip(rows,measurements)):
        columns='id,session_id,person_id,exercise_id,name,position,measurement_type,target_sets,target_reps,target_duration_seconds,unit,weight_meaning,notes,actual_weight_tenths_lb,actual_duration_seconds,increase_next_time'
        stored=(uuid4().hex,identity,person_id,row['exercise_id'],row['name'],position,row['measurement_type'],row['target_sets'],row['target_reps'],row['target_duration_seconds'],row['unit'],row['weight_meaning'],row['notes'],result['actual_weight_tenths_lb'],result['actual_duration_seconds'],result['increase_next_time'])
        if modern:columns+=',weight_basis';stored+=(row.get('weight_basis','not_configured'),)
        if db.execute('PRAGMA user_version').fetchone()[0]>=10:
            from .repetitions import encode
            columns+=',actual_reps_json';stored+=(encode(result.get('actual_reps')),)
        if db.execute('PRAGMA user_version').fetchone()[0]>=11:
            columns+=',reps_required';stored+=(int(row['measurement_type']=='weight'),)
        if row.get('capabilities') is not None:
            columns+=',capabilities';stored+=(row['capabilities'],)
        db.execute(f"INSERT INTO historical_entries({columns}) VALUES ({','.join('?' for _ in stored)})",stored)
        if row.get('capabilities') is not None:
            from .measurements import insert_sets
            insert_sets(db,stored[0],result['sets'],'historical')
    if db.execute("PRAGMA user_version").fetchone()[0] == 15:
        from .normalized_history import refresh
        refresh(db, person_id, identity)
    return identity


def validate_chain(db, person_id, identity):
    """Check one immutable snapshot through every revision before extending it."""
    if canonical(db):
        return native.validate_chain(db,*native.read(db,person_id,identity))
    parent, rows = original(db, person_id, identity)
    try:
        current = value_state(parent, rows)
        validate_state(parent, rows, current)
        for index, change in enumerate(audit(db, person_id, identity), 1):
            if change["revision"] != index or change["before"] != current:
                raise StorageError("Correction audit chain verification failed.")
            validate_state(parent, rows, change["after"], allow_normalized=db.execute("PRAGMA user_version").fetchone()[0]>=15)
            if db.execute("PRAGMA user_version").fetchone()[0] == 15:
                from .normalized_history import verify_transition
                verify_transition(rows, current, change["after"])
            current = change["after"]
    except (ValueError, TypeError, LookupError, OverflowError, RecursionError) as error:
        raise StorageError("Correction audit validation failed.") from error


def correct(db, person_id, identity, values):
    """Append before/after values after confirmation and compare-and-swap revision."""
    validate_chain(db, person_id, identity)
    parent,rows=effective(db,person_id,identity)
    if db.execute("PRAGMA user_version").fetchone()[0] == 15:
        from .normalized_history import verify_before_correction
        verify_before_correction(db, person_id, identity, rows)
    if values.get('confirm')!='yes':
        raise c.ValidationError('Confirm the correction before applying it.')
    if values.get('correction_revision')!=str(parent['correction_revision']):
        raise w.RevisionConflict('This workout was corrected in another page. Reload before applying changes.')
    day,clock,stamp=occurrence(w.field(values,'workout_date'),w.field(values,'workout_time'),parent['timezone'],w.field(values,'fold'))
    # The UI edits clock minutes only. An unchanged displayed minute must not
    # erase original seconds/microseconds during a measurement-only correction.
    if len(w.field(values,'workout_time'))==5 and day==parent['workout_date'] and clock and parent['workout_time'] and clock[:5]==parent['workout_time'][:5] and stamp and parent['occurred_at']:
        if datetime.fromisoformat(stamp).replace(second=0,microsecond=0)==datetime.fromisoformat(parent['occurred_at']).replace(second=0,microsecond=0):
            clock,stamp=parent['workout_time'],parent['occurred_at']
    same_instant = (stamp is None and parent['occurred_at'] is None) or (stamp is not None and parent['occurred_at'] is not None and datetime.fromisoformat(stamp).replace(microsecond=0)==datetime.fromisoformat(parent['occurred_at']).replace(microsecond=0))
    if day==parent['workout_date'] and clock==parent['workout_time'] and same_instant:
        # Preserve native fractional seconds only when the chosen instant is
        # unchanged. A repeated-hour fold change must retain its new UTC instant.
        stamp=parent['occurred_at']
    after=dict(workout_date=day,workout_time=clock,occurred_at=stamp,entries=entered_measurements(rows,values,db.execute('PRAGMA user_version').fetchone()[0]>=10))
    if canonical(db):
        after.pop("workout_time")
        for item in after["entries"]:
            item.pop("actual_duration_seconds",None)
        if after == native.state(parent,rows):
            raise c.ValidationError("No corrected values were changed.")
        return native.revise(db,parent,rows,after)
    visible_before = dict(
        workout_date=parent["workout_date"], workout_time=parent["workout_time"],
        occurred_at=parent["occurred_at"],
        entries=[{key: row[key] for key in result} for row,result in zip(rows,after["entries"])])
    if after == visible_before:
        raise c.ValidationError("No corrected values were changed.")
    if db.execute("PRAGMA user_version").fetchone()[0] == 15:
        from .normalized_history import correction
        _, raw_rows = raw_effective(db, person_id, identity)
        after["entries"] = [
            correction(raw, shown, entered) if raw.get("capabilities") is None else entered
            for raw, shown, entered in zip(raw_rows, rows, after["entries"])
        ]
    latest=db.execute('SELECT after_json FROM workout_corrections WHERE workout_id=? ORDER BY revision DESC LIMIT 1',(identity,)).fetchone()
    before=json.loads(latest[0]) if latest else value_state(*raw_effective(db,person_id,identity))
    if after==before:
        raise c.ValidationError('No corrected values were changed.')
    db.execute('INSERT INTO workout_corrections VALUES (?,?,?,?,?,?,?)',
               (uuid4().hex,identity,person_id,parent['correction_revision']+1,w.now().isoformat(),json_text(before),json_text(after)))
    if db.execute("PRAGMA user_version").fetchone()[0] == 15:
        from .normalized_history import refresh
        refresh(db, person_id, identity)
    return parent['correction_revision']+1


def previous_comparable(db, person_id, parent, entry):
    """Use effective chronology for backdated/corrected reference performance."""
    local=datetime.fromisoformat(parent['started_at']).astimezone(ZoneInfo(parent['timezone']))
    cutoff=(parent['workout_date'],local.strftime('%H:%M:%S'))
    last = None
    for identity in history_index.ordered_ids(db, person_id, exercise=entry['exercise_id']):
        if identity == parent['id']:
            continue
        workout, rows = effective(db, person_id, identity)
        if workout['occurred_at']:
            if datetime.fromisoformat(workout['occurred_at']) >= datetime.fromisoformat(parent['started_at']):
                continue
        elif (workout['workout_date'], '') >= cutoff:
            continue
        for row in reversed(rows):
            if not _compatible(row, entry):
                continue
            match = dict(row, workout_date=workout['workout_date'])
            if last is None:
                last = match
            if w.count_performed([row]):
                return last, match
    return last, None


def _compatible(row, entry):
    """Match by permanent identity, captured capabilities and weight convention."""
    from .measurements import LEGACY

    entry = dict(entry)
    if any(row[key] != entry[key] for key in ('exercise_id', 'unit')):
        return False
    caps = row.get('capabilities') or LEGACY.get(row['measurement_type'])
    if caps != (entry.get('capabilities') or LEGACY.get(entry['measurement_type'])):
        return False
    # A dormant assigned basis has no meaning for reps/duration-only results.
    if not caps & 1:
        return True
    basis = row.get('weight_basis', 'not_configured')
    if basis != entry.get('weight_basis', 'not_configured'):
        return False
    return basis != 'not_configured' or row['weight_meaning'] == entry['weight_meaning']
