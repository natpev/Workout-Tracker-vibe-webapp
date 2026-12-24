# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Regression checks using only disposable, explicitly upgraded fixtures."""

from io import BytesIO
import re
from uuid import uuid4

import pytest
from pypdf import PdfReader
from workout_tracker import create_app, catalog as c, ego_lifts as ego, reports
from workout_tracker.storage import database_session
from test_release110 import setup


def browser(root):
    return create_app(dict(TESTING=True, WORKOUT_DATA_ROOT=root)).test_client()


@pytest.mark.parametrize("change", ["defaults", "routine", "lift", "rename"])
def test_signed_deletion_requires_current_review(native_root, change):
    """A valid CSRF token and typed acknowledgment cannot authorize stale data."""
    client = browser(native_root)
    with database_session(native_root, write=True) as db:
        person, routine, exercise = setup(db)
    path = f"/people/{person}/permanent-delete/exercise/{exercise}"

    def review():
        page = client.get(path)
        assert page.status_code == 200
        fields = dict(
            re.findall(r'name="(csrf_token|revision)" value="([^"]+)"', page.text)
        )
        return dict(fields, phrase="DELETE", confirm="yes")

    old = review()
    with database_session(native_root, write=True) as db:
        if change == "defaults":
            db.execute(
                "UPDATE exercise_defaults SET target_sets=2 WHERE exercise_id=?",
                (exercise,),
            )
        elif change == "routine":
            db.execute(
                "UPDATE routine_exercises SET target_sets=2 WHERE routine_id=?",
                (routine,),
            )
        elif change == "rename":
            c.update_definition(db, person, exercise, "Renamed", "rename")
        else:
            ego.save(
                db,
                person,
                exercise,
                dict(weight="50", repetitions="1", submission_id=uuid4().hex),
            )
    stale = client.post(path, data=old)
    assert stale.status_code in (400, 409) and "Review the current impact" in stale.text
    assert client.post(path, data=dict(old, revision="invalid")).status_code == 409
    with database_session(native_root) as db:
        assert c.definition(db, person, exercise)
    assert client.post(path, data=review()).status_code == 303
    with database_session(native_root) as db:
        assert not db.execute(
            "SELECT id FROM exercises WHERE id=?", (exercise,)
        ).fetchone()


@pytest.mark.parametrize(
    "day,prior",
    [
        ("0001-01-01", None),
        ("0001-01-02", "0001-01-01"),
        ("2000-03-01", "2000-02-29"),
        ("2024-01-01", "2023-12-31"),
        ("9999-12-31", "9999-12-30"),
    ],
)
def test_report_date_bounds(native_root, day, prior):
    """Frequency bars and previous periods must stay within Python's calendar."""
    from test_reports import seed
    from workout_tracker import history

    person_id, _, identity = seed(native_root)
    with database_session(native_root) as db:
        person = dict(c.person(db, person_id))
        parent, rows = history.effective(db, person_id, identity)
    # Override the date in the report input only, leaving saved records intact.
    parent.update(workout_date=day, occurred_at=None, workout_time=None)
    report = reports.build(person, [(parent, rows)], day, day, "UTC")
    assert report["frequency"]["monthly"][-1]["label"] == day[:7]
    if prior:
        assert report["previous_start"].isoformat() == prior
    else:
        assert report["previous_count"] is None and report["change"] == "Unavailable"
        pdf = PdfReader(BytesIO(reports.pdf_bytes(report)))
        assert "Unavailable" in pdf.pages[0].extract_text()
    with pytest.raises(c.ValidationError, match="No completed"):
        reports.build(person, [], day, day, "UTC")


def test_ego_pages_and_personal_records(native_root):
    """The all-time winner is beyond page one. Another person's lift never qualifies."""
    with database_session(native_root, write=True) as db:
        person, _, exercise = setup(db)
        other = c.create_person(db, "Another")
        for i in range(31):
            ego.save(
                db,
                other if i == 30 else person,
                exercise,
                dict(
                    weight=str(999 if i == 30 else 100 - i),
                    repetitions=str(1 + i % 13),
                    submission_id=uuid4().hex,
                ),
            )
        queries = []
        db.set_trace_callback(queries.append)
        recent = ego.history(db, person, exercise, limit=5)
        db.set_trace_callback(None)
        query = next(sql for sql in queries if "FROM ego_lifts" in sql)
        assert "LIMIT 5" in query and person in query and exercise in query
        assert any(
            "ego_lifts_person_exercise" in row[3]
            for row in db.execute("EXPLAIN QUERY PLAN " + query)
        )
        full = ego.history(db, person, exercise)
        assert recent == full[:5]
        expected = ego.records(full)[0]
        actual = ego.personal_records(db, person, exercise)[0]
        assert actual["heaviest"]["id"] == expected["heaviest"]["id"]
        assert actual["estimate"] == expected["estimate"]
    client = browser(native_root)
    path = f"/people/{person}/ego-history?exercise={exercise}&progress_range=all"
    for page, count, rel in ((1, 25, "next"), (2, 5, "prev")):
        response = client.get(path + f"&page={page}")
        assert response.status_code == 200
        assert response.text.count('class="ego-history-row"') == count
        assert f'rel="{rel}"' in response.text
        assert "100.0 lb" in response.text and "999.0 lb" not in response.text
    for invalid in (
        "page=-1",
        "page=" + "1" * 5000,
        "progress_from=no",
        "progress_exercise=unknown",
    ):
        assert client.get(path + "&" + invalid).status_code == 400
