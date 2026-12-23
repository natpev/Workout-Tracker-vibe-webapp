# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Synthetic per-person weigh-ins, revision safety and observed-day trend arithmetic."""

import pytest
from workout_tracker import body_weight as b, catalog as c
from workout_tracker.storage import database_session
from test_unified_measurements import unified_root


def test_multiple_readings_and_equal_day_trends(unified_root):
    """Repeated weights/times are genuine independent Manual rows; days get equal weight."""
    with database_session(unified_root, write=True) as db:
        a = c.create_person(db, "A")
        other = c.create_person(db, "B")
        ids = []
        for day, clock, weight in [
            ("2020-01-01", "08:00", "200"),
            ("2020-01-01", "18:00", "220"),
            ("2020-01-02", "08:00", "230"),
        ]:
            ids.append(
                b.manual(db, a, dict(date=day, time=clock, weight=weight), "UTC")
            )
        assert len(set(ids)) == 3 and len(b.records(db, a, "UTC")) == 3
        assert not b.records(db, other, "UTC")
        trend = b.trends(b.records(db, a, "UTC"))
        assert trend[0]["daily"] == 210000 and trend[1]["ma7"] == 220000
        with pytest.raises(c.MissingRecord):
            b.record(db, other, ids[0])
        b.manual(
            db,
            a,
            dict(date="2020-01-01", time="08:00", weight="201.125", revision="0"),
            "UTC",
            ids[0],
        )
        assert b.record(db, a, ids[0])["weight_milli_lb"] == 201125
        with pytest.raises(c.ValidationError):
            b.remove(db, a, ids[0], dict(revision="1"))
        b.remove(db, a, ids[0], dict(confirm="yes", revision="1"))
        assert len(b.records(db, a, "UTC")) == 2
        assert db.execute("SELECT count(*) FROM body_weight_audit").fetchone()[0] == 5


@pytest.mark.parametrize("bad", ["", "0", "-1", "NaN", "Infinity", "1.1234", "bad"])
def test_invalid_body_weight_never_becomes_zero(bad):
    """Invalid values do not silently create a plausible reading."""
    with pytest.raises(c.ValidationError):
        b.amount(bad)


def test_workout_direct_resume_and_retry(unified_root):
    """No remote calls; one draft survives refresh/retry without body rows."""
    from workout_tracker import create_app, workouts as w
    from test_phase8_deletion import token

    with database_session(unified_root, write=True) as db:
        person = c.create_person(db, "Prompt")
        routine = c.create_routine(db, person, "Routine")
        c.add_entry(
            db,
            person,
            routine,
            dict(
                name="Plank",
                measurement_type="flex",
                capabilities=4,
                target_sets="2",
                seconds="45",
            ),
        )
        session, _ = w.start(db, person, routine, "UTC")
    client = create_app(
        {"TESTING": True, "WORKOUT_DATA_ROOT": unified_root, "WORKOUT_TIMEZONE": "UTC"}
    ).test_client()
    path = f"/people/{person}/workouts/{session}"
    response = client.get(path, follow_redirects=True)
    assert response.status_code == 200 and not response.history
    assert client.post(path + "/weigh-in", data=dict(csrf_token=token(response))).status_code == 404
    assert response.status_code == 200 and b"workout-form" in response.data
    assert client.get(path).status_code == 200
    with database_session(unified_root) as db:
        assert db.execute("SELECT count(*) FROM body_weights").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM workout_sessions").fetchone()[0] == 1
        if db.execute("PRAGMA user_version").fetchone()[0] == 16:
            assert not db.execute("SELECT 1 FROM sqlite_schema WHERE name='workout_weighin_prompts'").fetchone()
        else:
            assert db.execute("SELECT count(*) FROM workout_weighin_prompts").fetchone()[0] == 0


@pytest.mark.parametrize(
    "raw",
    [
        "1E+99999999",
        "1E-99999999",
        "1E0",
        "1" * 20000,
        "9223372036854775.808",
        "10.0100",
        "1.000" + "0" * 60 + "1",
        "1_000",
        ".",
        "  -10.1 ",
        "0.000",
        " 12 lb",
        None,
        True,
    ],
)
def test_manual_weights_reject_bad_input_before_numeric_operations(raw):
    """Malformed or excessive precision must never round to a plausible value."""
    with pytest.raises(b.InputError, match="positive body weight"):
        b.amount(raw)


def test_exact_manual_precision_and_storage_limits():
    assert b.amount("  10.001  ") == 10001
    assert b.amount(".001") == 1
    assert b.amount("123.") == 123000
    assert b.amount("9223372036854775.807") == 2**63 - 1


def test_calendar_trends_match_direct_reference_with_linear_date_parsing(monkeypatch):
    """Old daily-first formula across leap day, year changes, gaps and exact edges."""
    from datetime import date, timedelta
    from fractions import Fraction
    from unittest.mock import Mock

    first = date(2019, 12, 29)
    days = [0, 2, 3, 6, 7, 29, 30, 59, 61, 62, 63, 1000]
    data = {
        first + timedelta(days=i): [100000 + i, 100002, 100017]
        if i % 2
        else [99000 + i]
        for i in days
    }
    readings = [
        dict(day=day.isoformat(), weight_milli_lb=measurement)
        for day, values in reversed(data.items())
        for measurement in values
    ]
    means = {day: Fraction(sum(values), len(values)) for day, values in data.items()}
    expected = []
    for day, mean in means.items():
        point = {"day": day.isoformat(), "daily": mean}
        for size in (7, 30):
            chosen = [
                value
                for other, value in means.items()
                if day - timedelta(days=size - 1) <= other <= day
            ]
            point[f"ma{size}"] = sum(chosen) / len(chosen)
        expected.append(point)
    parse = Mock(wraps=b.h.parse_date)
    monkeypatch.setattr(b.h, "parse_date", parse)
    assert b.trends([]) == []
    assert b.trends(readings) == expected
    assert parse.call_count <= len(days)
    assert b.trends([dict(day="0001-01-01", weight_milli_lb=123)])[-1]["ma30"] == 123


def test_filtered_trends_use_corrected_data_and_prior_days(unified_root):
    """The first plotted day still uses earlier observations in its calendar windows."""
    from workout_tracker import garmin

    with database_session(unified_root, write=True) as db:
        person = c.create_person(db, "Weight test")
        previous = dict(date="2020-02-29", time="23:59", weight="120")
        entry = b.manual(db, person, previous, "America/New_York")
        previous.update(weight="125.125", revision="0")
        b.manual(db, person, previous, "America/New_York", entry)
        today = dict(date="2020-03-01", time="00:03", weight="130")
        b.manual(db, person, today, "America/New_York")
        garmin.import_weights(
            db,
            person,
            garmin.decoded_weights(
                '[{"timestampGMT":"2020-03-01T06:00:00Z","weight":100000}]'
            ),
        )
        filters = {"from": "2020-03-01", "to": "2020-03-01"}
        zone = "America/New_York"
        assert len(b.records(db, person, zone, filters)) == 2
        combined = b.records(db, person, zone, filters, include_lookback=True)
        assert b.trends(combined)[-1]["daily"] == 175250
        manual = b.records(
            db, person, zone, dict(filters, source="manual"), include_lookback=True
        )
        assert b.trends(manual)[-1]["ma7"] * 2 == 255125
        assert not b.records(db, person, zone, {"to": "2020-02-28"})
        with pytest.raises(b.InputError):
            b.records(
                db,
                person,
                zone,
                {"from": "2020-03-01", "to": "2020-02-29"},
                include_lookback=True,
            )


def test_body_pages_preserve_filters_and_break_ties_by_identity(unified_root):
    """Stable links expose each same-time reading once, without cross-person rows."""
    from html import unescape
    import re
    from workout_tracker import create_app
    from workout_tracker.pagination import PAGE_SIZE
    from test_phase8_deletion import token

    values = dict(date="2020-02-29", time="00:15", weight="170")
    with database_session(unified_root, write=True) as db:
        person = c.create_person(db, "Alex")
        other = c.create_person(db, "Blair")
        entries = sorted(
            b.manual(db, person, values, "UTC") for _ in range(PAGE_SIZE + 2)
        )
        b.manual(db, other, dict(values, weight="222.222"), "UTC")
    client = create_app(
        {"TESTING": True, "WORKOUT_DATA_ROOT": unified_root, "WORKOUT_TIMEZONE": "UTC"}
    ).test_client()
    path = f"/people/{person}/weight"
    result = client.get(path + "?from=2020-02-29&order=oldest&source=manual")
    first = result.text
    link = unescape(re.search(r'href="([^"]+)" rel="next"', first)[1])
    assert "page=2" in link and "source=manual" in link
    assert "order=oldest" in link and "from=2020-02-29" in link
    second = client.get(link).text
    assert 'rel="prev"' in second and 'rel="next"' not in second
    assert "222.222" not in first + second
    assert re.findall(r'/weight/([0-9a-f]{32})"', first) == entries[:PAGE_SIZE]
    assert re.findall(r'/weight/([0-9a-f]{32})"', second) == entries[PAGE_SIZE:]
    assert client.get(path + "?page=1e12").status_code == 400
    for bad in ("9e9999999", "123.0000", "9" * 10000):
        response = client.post(
            path, data=dict(values, csrf_token=token(result), weight=bad)
        )
        assert response.status_code == 400
        assert (
            b'aria-invalid="true" aria-describedby="body-weight-error"' in response.data
        )
