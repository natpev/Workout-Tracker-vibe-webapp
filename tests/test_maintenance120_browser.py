# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Test full filter round trips and recoverable Ego preview errors on loopback."""

from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
import pytest
from workout_tracker import ego_lifts
from workout_tracker.storage import database_session
from test_release110_browser import unified_root, release_page

pw = pytest.importorskip("playwright.sync_api")


def test_ego_retry_errors_and_return_to_progress(release_page):
    page, base, info = release_page
    person = info["person"]
    progress, exercise = info["exercises"][:2]
    page.set_viewport_size({"width": 390, "height": 844})
    path = f"{base}/people/{person}"
    page.goto(path + "/ego-lifts")
    page.route("**/ego-lifts?*", lambda route: route.abort(), times=1)
    page.select_option("#ego-exercise", exercise)
    retry = page.get_by_role("button", name="Retry")
    pw.expect(retry).to_be_visible()
    retry.press("Enter")
    pw.expect(page.locator("#ego-preview .exercise-icon")).to_have_count(2)
    page.click("#ego-select-button")
    page.fill('[name="weight"]', "50")
    page.fill('[name="repetitions"]', "0")
    page.get_by_role("button", name="Save Lift").click()
    bad = page.locator('[name="repetitions"]')
    pw.expect(bad).to_have_attribute("aria-invalid", "true")
    pw.expect(bad).to_have_attribute("aria-describedby", "ego-error")
    pw.expect(page.locator("#ego-error")).to_contain_text("Repetitions")
    with database_session(info["root"], write=True) as db:
        for _ in range(27):
            ego_lifts.save(
                db,
                person,
                exercise,
                dict(weight="42", repetitions="2", submission_id=uuid4().hex),
            )
    page.goto(
        path
        + f"/progress?exercise={progress}&range=custom&from=2024-01-01&to=2024-02-29"
    )
    assert "Exercise Progress" in page.title()
    page.get_by_role("link", name="Ego History").click()
    page.select_option('select[name="exercise"]', exercise)
    page.get_by_role("button", name="Apply filter").click()
    page.locator('a[rel="next"]').click()
    for action in ("Save correction", "Delete lift"):
        page.locator(".ego-history-row a").first.click()
        page.fill('[name="weight"]', "51")
        page.check('[name="confirm"]')
        page.get_by_role("button", name=action).click()
        pw.expect(page.locator("h1")).to_have_text("Ego History")
        assert "Ego History" in page.title()
        args = parse_qs(urlsplit(page.url).query)
        assert args["exercise"] == [exercise] and args["page"] == ["2"]
        assert args["progress_exercise"] == [progress]
    page.get_by_role("link", name="Progress", exact=True).click()
    assert parse_qs(urlsplit(page.url).query) == {
        "exercise": [progress],
        "range": ["custom"],
        "from": ["2024-01-01"],
        "to": ["2024-02-29"],
    }
    pw.expect(page.locator("#progress-exercise")).to_have_value(progress)
