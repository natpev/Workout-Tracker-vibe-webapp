# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Workout-service and schema tests use only disposable migrated fixtures.

Services run inside real SQLite transactions; failure tests assert committed
state survives bad input and stale revisions. No real workouts are accessed.
"""

from archive_inputs import workouts as source_workouts
from datetime import datetime, timezone
import sqlite3
from unittest.mock import patch

import pytest

from workout_tracker import catalog as c, workouts as w
from workout_tracker.storage import database_session


from native_workflows import mixed as seed


def data(db, person, identity, **values):
    """Build a valid blank-entry update at the current persisted revision."""
    parent = w.session(db, person, identity)
    rows = source_workouts.entries(db, person, identity)
    return dict(revision=str(parent['revision']),entry_id=rows[0]['id'],current_position='0',weight='',automatic_sets='yes',increase='', **values)


@pytest.mark.parametrize('raw,expected', [('40.99',409),('42.56',425),('40',400),('0',0),('0.09',0),('.5',5),('',None),('40.99999999999999',409)])
def test_weight_exact_truncation(raw, expected):
    """Extra digits truncate without float rounding; explicit zero differs from NULL."""
    assert w.weight_tenths(raw) == expected


@pytest.mark.parametrize('raw', ['-1','NaN','Infinity','1e3','1,2','abc','..5', '922337203685477581'])
def test_weight_rejects_malformed_and_out_of_range(raw):
    """Only finite nonnegative decimal text within SQLite's integer range is valid."""
    with pytest.raises(c.ValidationError):
        w.weight_tenths(raw)


@pytest.mark.parametrize('minutes,seconds,expected', [('','',None),('0','1',1),('0','45',45),('1','5',65),('2','0',120)])
def test_duration_conversion(minutes, seconds, expected):
    """One duration is stored in seconds regardless of set count."""
    assert w.duration_seconds(minutes, seconds) == expected


@pytest.mark.parametrize('minutes,seconds', [('0','0'),('-1',''),('','-1'),('-1','1'),('1','-60'),('1','1.5'),('x','0')])
def test_duration_partial_zero_and_invalid(minutes, seconds):
    """Negative, zero and malformed durations must never become skips."""
    with pytest.raises(c.ValidationError):
        w.duration_seconds(minutes, seconds)


def test_start_snapshot_one_draft_timezone_and_independent_users(native_root):
    """Start records server-local date, snapshots and blank values; retry resumes."""
    with database_session(native_root, write=True) as db:
        a,b,r,item = seed(db)
        with patch.object(w, 'now', return_value=datetime(2026,1,2,2,0,tzinfo=timezone.utc)):
            identity, created = w.start(db,a,r,'America/Indiana/Indianapolis')
        assert created and w.session(db,a,identity)['workout_date'] == '2026-01-01'
        rows = w.entries(db,a,identity)
        assert w.count_performed(rows) == 0
        assert len(rows) == 2 and rows[0]['name'] == 'Bench' and rows[1]['target_duration_seconds'] == 45
        assert w.start(db,a,r,'UTC') == (identity,False)
        c.update_entry(db,a,r,item,dict(capabilities=4,target_sets='5',minutes='1',seconds='0'),confirmed_type_change=True)
        c.update_definition(db,a,rows[0]['exercise_id'],'Renamed','rename')
        db.execute('DELETE FROM routine_exercises WHERE id=?',(item,))
        db.execute('UPDATE routines SET archived=1 WHERE id=?',(r,))
        assert w.entries(db,a,identity)[0]['name'] == 'Bench'
        assert w.entries(db,a,identity)[0]['capabilities'] == 3
        copied = c.create_routine(db,b,'Independent')
        c.add_entry(db,b,copied,dict(name='Time',capabilities=4,target_sets='1',minutes='0',seconds='1'))
        other,_ = w.start(db,b,copied,'UTC')
        assert other != identity and w.active(db,b)['id'] == other


def test_saves_progress_conflicts_and_completion_retries(native_root):
    """Zero counts; a stale revision cannot erase saved data; finish is idempotent."""
    with database_session(native_root,write=True) as db:
        a,b,r,_ = seed(db)
        identity,_ = w.start(db,a,r,'UTC')
        payload = data(db,a,identity)
        payload.update(weight='0',reps_0='0')
        payload['increase']='1'
        w.update(db,a,identity,payload)
        with pytest.raises(w.RevisionConflict):
            w.update(db,a,identity,payload)
        rows=w.entries(db,a,identity)
        assert rows[0]['actual_weight_tenths_lb'] == 0 and rows[0]['increase_next_time'] == 1
        assert w.count_performed(rows) == 1
        with pytest.raises(c.MissingRecord):
            w.session(db,b,identity)
        current=data(db,a,identity)
        current.update(weight='40.99',reps_0='12')
        w.finish(db,a,identity,current)
        assert w.session(db,a,identity)['status']=='completed'
        assert w.entries(db,a,identity)[1]['sets'][0]['actual_duration_seconds'] is None
        assert len(w.entries(db,a,identity))==2
        assert w.finish(db,a,identity,payload)['status']=='completed'
        assert db.execute('SELECT count(*) FROM workout_sessions').fetchone()[0]==1
        with pytest.raises(w.RevisionConflict):
            w.discard(db,a,identity,{'revision':'0','confirm':'yes'})


def test_failed_later_update_keeps_previous_commit(native_root):
    """A malformed timed update rolls back while previously saved weight survives."""
    with database_session(native_root,write=True) as db:
        a,_,r,_=seed(db)
        identity,_=w.start(db,a,r,'UTC')
        payload=data(db,a,identity); payload['weight']='42.56'
        w.update(db,a,identity,payload)
    with pytest.raises(c.ValidationError):
        with database_session(native_root,write=True) as db:
            payload=data(db,a,identity)
            payload.update(entry_id=w.entries(db,a,identity)[1]['id'],minutes_0='1',seconds_0='bad')
            w.update(db,a,identity,payload)
    with database_session(native_root) as db:
        assert w.entries(db,a,identity)[0]['actual_weight_tenths_lb']==425
        assert w.session(db,a,identity)['revision']==1


def test_all_skipped_confirmation_and_discard_removes_only_draft(native_root):
    """Unconfirmed finish rolls back; confirmed discard removes its draft and linked sets."""
    with database_session(native_root,write=True) as db:
        a,_,r,_=seed(db); identity,_=w.start(db,a,r,'UTC')
    with pytest.raises(w.AllSkipped):
        with database_session(native_root,write=True) as db:
            w.finish(db,a,identity,data(db,a,identity))
    with database_session(native_root,write=True) as db:
        assert w.session(db,a,identity)['revision']==0
        with pytest.raises(c.ValidationError):
            w.discard(db,a,identity,{'revision':'0'})
        w.discard(db,a,identity,{'revision':'0','confirm':'yes'})
        assert db.execute("SELECT count(*) FROM workout_sessions").fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM workout_entries").fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM workout_sets").fetchone()[0]==0
        assert w.active(db,a) is None
        next_id,_=w.start(db,a,r,'UTC')
        payload=data(db,a,next_id);payload['confirm_all_skipped']='yes'
        w.finish(db,a,next_id,payload)
        assert all(row['actual_weight_tenths_lb'] is None and all(item['actual_duration_seconds'] is None for item in row['sets']) for row in w.entries(db,a,next_id))


def test_previous_matching_skip_and_increase_no_prefill(native_root):
    """Reference lookups isolate owner/type and retain last performed after a skip."""
    from native_workflows import mixed
    with database_session(native_root,write=True) as db:
        a,_,r,_=mixed(db)
        first,_=w.start(db,a,r,'UTC')
        payload=data(db,a,first);payload.update(automatic_sets='yes',reps_0='12',weight='40.99',increase='1')
        w.finish(db,a,first,payload)
        second,_=w.start(db,a,r,'UTC')
        payload=data(db,a,second);payload.update(automatic_sets='yes',confirm_all_skipped='yes')
        w.finish(db,a,second,payload)
        third,_=w.start(db,a,r,'UTC')
        row=w.entries(db,a,third)[0]
        prior,performed=w.previous(db,a,w.session(db,a,third),row)
        assert w.display_measurement(prior)=='Set 1: Skipped; Set 2: Skipped; Set 3: Skipped'
        assert w.display_measurement(performed)=='40.9 lb; Set 1: 12 reps; Set 2: Skipped; Set 3: Skipped' and performed['increase_next_time']==1
        assert row['actual_weight_tenths_lb'] is None
        with pytest.raises(sqlite3.IntegrityError):
            db.execute('UPDATE workout_entries SET actual_weight_tenths_lb=999 WHERE session_id=?',(first,))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute('DELETE FROM workout_entries WHERE session_id=?',(first,))


@pytest.mark.parametrize('change', ['actual_weight_tenths_lb=-1','actual_weight_tenths_lb=1.5',
                                 'actual_duration_seconds=1','actual_weight_tenths_lb=10,increase_next_time=NULL'])
def test_database_rejects_invalid_measurement_combinations(phase3_root,change):
    """Constraints protect types and NULL rules even if service validation is bypassed."""
    with database_session(phase3_root,write=True) as db:
        from test_history import seed as old_routine
        a,_,r,_=old_routine(db)
        identity,_=source_workouts.start(db,a,r,'UTC')
        row=source_workouts.entries(db,a,identity)[0]
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(f'UPDATE workout_entries SET {change} WHERE id=?',(row['id'],))


def test_previous_history_never_mixes_tracking_types_or_users(native_root):
    """Changing a routine's mode retains old snapshots but excludes incompatible reference values."""
    from native_workflows import mixed
    with database_session(native_root,write=True) as db:
        a,b,r,item=mixed(db)
        identity,_=w.start(db,a,r,'UTC')
        payload=data(db,a,identity);payload.update(automatic_sets='yes',reps_0='12',weight='0',increase='1')
        w.finish(db,a,identity,payload)
        c.update_entry(db,a,r,item,dict(capabilities=4,target_sets='3',seconds='45'),confirmed_type_change=True)
        next_id,_=w.start(db,a,r,'UTC')
        row=w.entries(db,a,next_id)[0]
        assert w.previous(db,a,w.session(db,a,next_id),row)==(None,None)
        payload=data(db,a,next_id);payload.update(automatic_sets='yes',minutes_0='0',seconds_0='1',increase='1')
        w.finish(db,a,next_id,payload)
        third,_=w.start(db,a,r,'UTC')
        row=w.entries(db,a,third)[0]
        prior,performed=w.previous(db,a,w.session(db,a,third),row)
        assert w.display_measurement(prior)=='Set 1: 0:01; Set 2: Skipped; Set 3: Skipped' and performed['increase_next_time']==1
        assert w.entries(db,a,identity)[0]['actual_weight_tenths_lb']==0
        assert w.entries(db,a,identity)[0]['capabilities']==3
        with pytest.raises(c.MissingRecord):
            w.start(db,b,r,'UTC')


def test_finish_failure_rolls_back_pending_input_and_completion(native_root):
    """An error after changing a pending entry cannot partially complete or erase a save."""
    with database_session(native_root,write=True) as db:
        a,_,r,_=seed(db);identity,_=w.start(db,a,r,'UTC')
        payload=data(db,a,identity);payload['weight']='40'
        w.update(db,a,identity,payload)
    original=w.entries;calls=0

    def fail_after_update(*args):
        """Raise on finish's post-update consistency read, after the pending SQL write."""
        nonlocal calls
        calls+=1
        if calls==2:
            raise c.ValidationError('simulated finish failure')
        return original(*args)

    with pytest.raises(c.ValidationError):
        with database_session(native_root,write=True) as db:
            payload=data(db,a,identity);payload.update(weight='42.56',reps_0='12')
            with patch.object(w,'entries',side_effect=fail_after_update):
                w.finish(db,a,identity,payload)
    with database_session(native_root) as db:
        assert w.entries(db,a,identity)[0]['actual_weight_tenths_lb']==400
        assert w.session(db,a,identity)['status']=='draft'
        assert w.session(db,a,identity)['revision']==1


def test_real_concurrent_start_and_update_serialization(native_root):
    """Independent connections serialize starts and reject one of two stale writes."""
    from concurrent.futures import ThreadPoolExecutor
    with database_session(native_root,write=True) as db:
        a,_,r,_=seed(db)

    def begin(_):
        """Start through a separately locked connection like another worker."""
        with database_session(native_root,write=True) as db:
            return w.start(db,a,r,'UTC')

    with ThreadPoolExecutor(max_workers=2) as pool:
        starts=list(pool.map(begin,range(2)))
    assert starts[0][0]==starts[1][0]
    assert sorted(result[1] for result in starts)==[False,True]
    identity=starts[0][0]
    with database_session(native_root) as db:
        payload=data(db,a,identity);payload['weight']='1'

    def write(_):
        """Both submit revision zero; exactly one may commit."""
        try:
            with database_session(native_root,write=True) as db:
                w.update(db,a,identity,payload)
            return 'saved'
        except w.RevisionConflict:
            return 'conflict'

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(write,range(2)))==['conflict','saved']
    with database_session(native_root) as db:
        assert w.session(db,a,identity)['revision']==1
