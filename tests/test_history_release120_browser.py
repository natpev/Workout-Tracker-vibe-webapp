# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Exercise overlapping points in a real, disposable schema-14 Chromium session."""

import pytest
from workout_tracker import catalog as c, history as h
from workout_tracker.storage import database_session
from test_release110_browser import unified_root, release_page

pw = pytest.importorskip("playwright.sync_api")


def test_coincident_set_tooltips(release_page):
    """Tab, arrows, Escape and repeated clicks distinguish identical measurements."""
    page, base, x = release_page
    page.set_viewport_size({"width": 320, "height": 720})
    with database_session(x["root"], write=True) as db:
        routine = c.create_routine(db, x["person"], "Keyboard tests")
        item = c.add_entry(
            db,
            x["person"],
            routine,
            dict(
                name="Example",
                capabilities=3,
                target_sets="2",
                target_reps="15",
                weight_basis="per_side",
            ),
        )
        exercise = c.entry(db, x["person"], routine, item)["exercise_id"]
        # Simulate the retained text from pre-basis configurations. Current
        # new exercises deliberately have no free-form meaning field.
        db.execute(
            "UPDATE routine_exercises SET weight_meaning=? WHERE id=?",
            ("Each handle", item),
        )
        form = h.prepare(
            db,
            x["person"],
            routine,
            dict(workout_date="2020-01-02", workout_time=""),
            "UTC",
        )
        h.complete_historical(
            db,
            x["person"],
            form,
            dict(
                weight_0="42",
                status_0_0="completed",
                reps_0_0="0",
                status_0_1="completed",
                reps_0_1="0",
            ),
        )
    with database_session(x["root"], write=True) as db:
        # A second workout at the same date and weight yields an overlapping point.
        form=h.prepare(db,x["person"],routine,dict(workout_date="2020-01-02",workout_time=""),"UTC")
        h.complete_historical(db,x["person"],form,dict(weight_0="42",status_0_0="completed",reps_0_0="0",status_0_1="completed",reps_0_1="0"))
    page.goto(base + f"/people/{x['person']}/progress?range=all&exercise={exercise}")
    chart = page.locator(".progress-series[data-kind=weight]")
    points = chart.locator(".chart-point")
    tip = chart.get_by_role("tooltip")
    points.first.focus()
    for text in ("2020-01-02", "42.0 lb", "Each handle", "Per Hand / Side"):
        pw.expect(tip).to_contain_text(text)
    page.keyboard.press("Tab")
    pw.expect(tip).to_contain_text("42.0 lb")
    page.keyboard.press("ArrowLeft")
    pw.expect(points.first).to_be_focused()
    page.keyboard.press("Escape")
    pw.expect(chart.locator("[data-chart-tooltip]")).to_be_hidden()
    points.last.click()
    pw.expect(tip).to_contain_text("42.0 lb")
    points.last.click()
    pw.expect(tip).to_contain_text("42.0 lb")
