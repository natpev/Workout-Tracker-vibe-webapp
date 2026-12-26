# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Actual legacy reps across readers and targeted, owner-bound history reads."""

from archive_inputs import catalog as source_catalog
from archive_inputs import history as source_history
import csv
from html import unescape
import re
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest

from workout_tracker import (
    catalog as c,
    create_app,
    history as h,
    reports,
    workouts as w,
)
from workout_tracker.csv_export import wide_csv
from workout_tracker.history_index import ordered_ids
from workout_tracker.migrations import migrate_storage
from workout_tracker.pagination import PAGE_SIZE
from workout_tracker.storage import database_session, initialize_storage
from test_release110 import setup


@pytest.mark.parametrize("version", [10, 11, 12])
def test_migrated_repetitions_and_corrections_agree_in_all_readers(tmp_path, version):
    """Exercise targets never substitute for missing actuals or explicit zero."""
    root = tmp_path / "legacy"
    initialize_storage(root)
    migrate_storage(root, version)
    with database_session(root, write=True) as db:
        owner = c.create_person(db, "Test")
        routine = c.create_routine(db, owner, "Legacy")
        item = source_catalog.add_entry(
            db,
            owner,
            routine,
            dict(
                name="Test weight",
                measurement_type="weight",
                target_sets="3",
                target_reps="15",
                weight_basis="per_side",
                weight_meaning="per hand",
            ),
        )
        exercise = c.entry(db, owner, routine, item)["exercise_id"]
        dates = dict(workout_date="2020-01-02", workout_time="09:30")
        form = source_history.prepare(db, owner, routine, dates, "UTC")
        raw = dict(weight_0="40", reps_0_0="12", reps_0_1="10", reps_0_2="0")
        identity = source_history.complete_historical(db, owner, form, raw)
        assert source_history.original(db, owner, identity)[1][0]["actual_reps"] == [12, 10, 0]
    migrate_storage(root, 14)
    with database_session(root, write=True) as db:

        def repetitions():
            row = source_history.effective(db, owner, identity)[1][0]
            assert row["weight_basis"] == "per_side"
            return row["actual_reps"]

        assert repetitions() == [12, 10, 0]
        source_history.correct(
            db,
            owner,
            identity,
            dict(
                raw,
                **dates,
                correction_revision="0",
                confirm="yes",
                reps_0_1="12",
                weight_0="45",
            ),
        )
        assert repetitions() == [12, 12, 0]
        assert source_history.original(db, owner, identity)[1][0]["actual_reps"] == [12, 10, 0]
        assert source_history.effective(db,owner,identity)[1][0]["actual_reps"]==[12,12,0]
    migrate_storage(root,16)
    with database_session(root) as db:
        charts = h.chart_series(db, owner, {"exercise": exercise})
        assert not any(chart["kind"] == "reps" for chart in charts)
        assert charts[0]["highest"]["raw"] == 450
        before=source_history.original(db,owner,identity)[1][0]
        assert [v["actual_reps"] for v in before["sets"]]==[12,10,0]
        assert "12; 12; 0" in wide_csv(db, owner, {}, [exercise])
        report = reports.build(
            dict(c.person(db, owner)),
            source_history.all_completed(db, owner),
            "2020-01-01",
            "2020-01-31",
            "UTC",
        )
        rows = csv.DictReader(
            reports.csv_bytes(report).decode("utf-8-sig").splitlines()
        )
        assert [int(row["actual_repetitions"]) for row in rows] == [12, 12, 0]
        assert report["total"] == 2160
    client = create_app(dict(TESTING=True, WORKOUT_DATA_ROOT=root)).test_client()
    detail = client.get(f"/people/{owner}/history/{identity}").text
    assert "Set 3: 0" in detail and "Set 2 repetitions: 10 → 12" in detail
    assert "Weight: 40.0 lb → 45.0 lb" in detail
    assert 'data-kind="reps"' not in client.get(f"/people/{owner}/progress?range=all").text


def test_targeted_history_and_reuse(native_root):
    """Corrected occurrence, chronology ties, filters, identities and bounded reads."""
    with database_session(native_root, write=True) as db:
        person, routine, exercise = setup(db)
        other = c.create_person(db, "Other person")
        values = dict(
            weight_0="42",
            status_0_0="completed",
            reps_0_0="0",
            status_0_1="skipped",
            status_0_2="skipped",
        )
        for index in range(PAGE_SIZE + 2):
            date = dict(workout_date="2020-01-02", workout_time="08:30")
            form = h.prepare(db, person, routine, date, "UTC")
            identity = h.complete_historical(db, person, form, values)
        h.correct(
            db,
            person,
            identity,
            dict(
                values,
                workout_date="2020-01-03",
                workout_time="",
                confirm="yes",
                correction_revision="0",
            ),
        )
        expected = [parent["id"] for parent, _ in h.all_completed(db, person)]
        assert list(ordered_ids(db, person)) == expected
        assert list(ordered_ids(db, other, exercise=exercise)) == []
        assert list(ordered_ids(db, person, start="2020-01-03")) == [identity]
        assert list(ordered_ids(db, person, end="2020-01-02")) == expected[1:]
        sid, _ = w.start(db, person, routine, "UTC")
        with patch.object(h, "effective", wraps=h.effective) as load:
            _, performed = w.previous(
                db, person, w.session(db, person, sid), w.entries(db, person, sid)[0]
            )
            assert performed["workout_date"] == "2020-01-03"
            assert load.call_count == 1
    client = create_app(dict(TESTING=True, WORKOUT_DATA_ROOT=native_root)).test_client()
    with patch.object(h, "all_completed", wraps=h.all_completed) as load:
        assert client.get(f"/people/{person}").status_code == 200
        assert load.call_count == 1
    query = {
        "exercise": exercise,
        "routine": routine,
        "from": "2020-01-01",
        "to": "2020-01-31",
    }
    # Fetch the entire page once, with no per-session effective lookups.
    with patch.object(h.native, "read", wraps=h.native.read) as batch, patch.object(
        h, "effective", wraps=h.effective
    ) as load:
        response = client.get(f"/people/{person}/history", query_string=query)
        assert response.status_code == 200
        load.assert_not_called()
        assert batch.call_count == 1
        assert batch.call_args.kwargs["page_ids"] == expected[:PAGE_SIZE]
    url = unescape(re.search(r'href="([^"]+)" rel="next"', response.text).group(1))
    assert parse_qs(urlsplit(url).query) == {
        key: [value] for key, value in dict(query, page="2").items()
    }
    second = client.get(url)
    assert second.status_code == 200 and 'rel="prev"' in second.text
    assert second.text.count('class="history-record"') == 2
    ids = re.findall(r"/history/([a-f0-9]{32})", response.text + second.text)
    assert ids == expected
