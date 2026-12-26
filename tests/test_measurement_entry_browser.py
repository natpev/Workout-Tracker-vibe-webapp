# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Chromium regressions for typing through delayed acknowledgments on disposable drafts."""

from archive_inputs import catalog as source_catalog
from archive_inputs import workouts as source_workouts
import pytest

from workout_tracker import catalog, workouts
from workout_tracker.migrations import migrate_storage
from workout_tracker.storage import database_session
from test_phase15 import ui_root
from test_release_browser import release_page

expect = pytest.importorskip("playwright.sync_api").expect


@pytest.fixture
def unified_root(ui_root):
    """Start one timed workout under schema 11, then migrate the open draft."""
    with database_session(ui_root, write=True) as db:
        person = catalog.create_person(db, "Legacy")
        routine = catalog.create_routine(db, person, "Timed")
        for name in ("First", "Second"):
            source_catalog.add_entry(
                db,
                person,
                routine,
                dict(name=name, measurement_type="time", target_sets="1", seconds="45"),
            )
        source_workouts.start(db, person, routine, "UTC")
    migrate_storage(ui_root, 16)
    return ui_root


def hold_response(page):
    """Let Flask finish, then delay the first response while the user edits."""
    page.evaluate("""() => {
        const send = window.originalFetch ||= window.fetch;
        window.requestCount = 0;
        window.release = null;
        window.fetch = async (...args) => {
            const hold = ++window.requestCount === 1;
            const response = await send(...args);
            if (hold) await new Promise(resolve => window.release = resolve);
            return response;
        };
    }""")


def assert_selection(input_field, expected):
    """A save must preserve the active node and selection, even for raw zeroes."""
    expect(input_field).to_have_value(expected)
    expect(input_field).to_be_focused()
    assert input_field.evaluate("e => [e.selectionStart, e.selectionEnd]") == [0, 1]


def test_legacy_duration_no_cursor_jump_or_double_count(release_page):
    """A stale success and a stale validation error both leave the newest edit intact."""
    page, base, data = release_page
    with database_session(data["root"]) as db:
        row = db.execute("SELECT * FROM workout_sessions").fetchone()
    page.set_viewport_size(dict(width=390, height=844))
    page.goto(f"{base}/people/{row['person_id']}/workouts/{row['id']}/resume")
    page.get_by_role("link", name="Resume workout").click()
    assert "/weigh-in" not in page.url
    minutes = page.locator("[name=minutes_0]")
    seconds = page.locator("[name=seconds_0]")
    expect(seconds).to_have_attribute("inputmode", "numeric")
    for first in ("75", "-1"):
        hold_response(page)
        seconds.fill(first)
        page.wait_for_function("() => !!window.release")
        seconds.fill("90")
        seconds.evaluate("e => e.setSelectionRange(0, 1)")
        page.wait_for_timeout(400)  # Let the debounce fire while a response is held.
        assert page.evaluate("window.requestCount") == 1
        page.evaluate("window.release()")
        expect(page.locator("#save-status")).to_have_text("✓ Saved")
        assert page.evaluate("window.requestCount") == 2
        assert_selection(seconds, "90")
        expect(minutes).to_have_value("")
        expect(page.locator("#save-error")).to_be_hidden()
    # The pair stays raw when moving between its two parts.
    seconds.press("Shift+Tab")
    expect(minutes).to_be_focused()
    minutes.fill("00")
    minutes.evaluate("e => e.setSelectionRange(0, 1)")
    expect(page.locator("#save-status")).to_have_text("✓ Saved")
    assert_selection(minutes, "00")
    minutes.press("Tab")
    expect(seconds).to_have_value("90")
    seconds.press("Tab")
    expect(minutes).to_have_value("1")
    expect(seconds).to_have_value("30")
    page.get_by_role("link", name="Next", exact=True).click()
    expect(page.locator("#exercise-name")).to_have_text("Second")
    page.get_by_role("link", name="Back", exact=True).click()
    expect(page.locator("#exercise-name")).to_have_text("First")
    page.reload()
    expect(minutes).to_have_value("1")
    expect(seconds).to_have_value("30")
    with database_session(data["root"]) as db:
        entry = workouts.entries(db, row["person_id"], row["id"])[0]
        assert entry["capabilities"] == 4
        assert "actual_duration_seconds" not in entry
        assert entry["sets"] == [dict(status="completed", actual_duration_seconds=90, actual_reps=None)]


def assert_linked(page, name, error_id):
    """The linked note must be unique and visible to assistive technology."""
    field = page.locator(f"[name={name}]")
    expect(field).to_have_attribute("aria-invalid", "true")
    assert error_id in field.get_attribute("aria-describedby").split()
    note = page.locator(f"#{error_id}")
    expect(note).to_have_count(1)
    expect(note).to_be_visible()
    return note


def test_new_draft_combined_fields_and_validation_recovery(release_page):
    """The shared error belongs to Set 2 and its three inputs, never Set 1."""
    page, base, data = release_page
    page.set_viewport_size(dict(width=844, height=390))
    with database_session(data["root"], write=True) as db:
        session, _ = workouts.start(db, data["person"], data["routine"], "UTC")
    url = f"{base}/people/{data['person']}/workouts/{session}"
    page.goto(url)
    assert "/weigh-in" not in page.url
    page.goto(url + "?position=5")
    reps = page.locator("#reps_1")
    seconds = page.locator("#seconds_1")
    reps.fill("00")
    reps.evaluate("e => e.setSelectionRange(0, 1)")
    expect(page.locator("#save-status")).to_have_text("✓ Saved")
    assert_selection(reps, "00")
    page.get_by_role("link", name="Next", exact=True).click()
    for field in ("reps_1", "minutes_1", "seconds_1"):
        note = assert_linked(page, field, "set_1-error")
        expect(note).to_contain_text("Set 2")
        expect(note).to_contain_text("repetitions + duration")
    expect(page.locator("#reps_0")).not_to_have_attribute("aria-invalid", "true")
    seconds.fill("0")
    expect(page.locator("#duration_1-error")).to_contain_text("positive")
    for field in ("minutes_1", "seconds_1"):
        assert_linked(page, field, "duration_1-error")
    expect(seconds).to_be_focused()
    seconds.fill("90")
    seconds.evaluate("e => e.setSelectionRange(0, 1)")
    expect(page.locator("#save-status")).to_have_text("✓ Saved")
    assert_selection(seconds, "90")
    for field in ("reps_1", "minutes_1", "seconds_1"):
        expect(page.locator(f"#{field}")).to_have_attribute("aria-invalid", "false")
    expect(page.locator("#workout-progress")).to_have_attribute("value", "0")
    page.reload()
    expect(page.locator("#minutes_1")).to_have_value("1")
    expect(seconds).to_have_value("30")
    expect(reps).to_have_value("0")


def test_historical_errors_link_to_the_correct_exercise_and_set(release_page):
    """The non-autosaving historical form needs the same links on a full POST."""
    page, base, data = release_page
    page.goto(f"{base}/people/{data['person']}/historical")
    page.get_by_label("Workout date", exact=True).fill("2020-01-02")
    page.get_by_role("button", name="Prepare historical workout").click()
    page.locator("#status_6_1").select_option("completed")
    page.locator("#reps_6_1").fill("10")
    page.locator("#seconds_6_1").fill("-1")
    page.get_by_role("button", name="Save historical workout").click()
    for field in ("minutes_6_1", "seconds_6_1"):
        note = assert_linked(page, field, "duration_6_1-error")
        expect(note).to_contain_text("Exercise 7: Set 2")
    assert_linked(page, "status_0_0", "status_0_0-error")
    expect(page.locator("#seconds_6_1")).to_have_value("-1")
    expect(page.locator("#reps_6_1")).to_have_value("10")
    expect(page.locator("#seconds_5_1")).not_to_have_attribute("aria-invalid", "true")
