# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Real Chromium shows normalized results without changing any original snapshot."""

import os
import shutil
from threading import Thread
import pytest
from werkzeug.serving import make_server
from workout_tracker import create_app, history as h
from workout_tracker.storage import database_session
from workout_tracker.migrations import migrate_storage
from test_release130 import legacy

pw = pytest.importorskip("playwright.sync_api")


@pytest.mark.parametrize("width", [390, 1280])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_normalized_progress_and_compact_workout(tmp_path, width, theme):
    root = tmp_path / "browser"
    person, _, routine, ids, _ = legacy(root)
    migrate_storage(root, 15)
    with database_session(root, write=True) as db:
        form = h.prepare(
            db, person, routine, dict(workout_date="2021-01-01", workout_time=""), "UTC"
        )
        fields = dict(weight_0="40")
        for index, count in ((0, 3), (1, 2), (2, 2)):
            for number in range(count):
                fields[f"status_{index}_{number}"] = (
                    "completed" if index != 2 else "skipped"
                )
                if index == 0:
                    fields[f"reps_{index}_{number}"] = "12"
                if index == 1:
                    fields[f"seconds_{index}_{number}"] = str(62 - number)
        h.complete_historical(db, person, form, fields)
    app = create_app(dict(TESTING=True, WORKOUT_DATA_ROOT=root, WORKOUT_TIMEZONE="UTC"))
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with pw.sync_playwright() as manager:
            browser = manager.chromium.launch(
                headless=True,
                executable_path=os.environ.get("WORKOUT_CHROMIUM")
                or shutil.which("chromium"),
            )
            page = browser.new_page(viewport=dict(width=width, height=844))
            page.goto(base + f"/settings?person_id={person}")
            page.select_option("#theme", theme)
            page.goto(base + f"/people/{person}/progress?range=all")
            pw.expect(page.locator(".progress-series[data-kind=reps]")).to_have_count(0)
            row = page.locator(".progress-series[data-kind=weight]").filter(
                has=page.get_by_role("heading", name="Row", exact=False)
            )
            # Each compatible occurrence shares one weight axis.
            assert page.locator(".progress-series[data-kind=weight]").count() == 2
            plank = page.locator(".progress-series[data-kind=time]").filter(
                has=page.get_by_role("heading", name="Plank", exact=False)
            )
            points = plank.locator(".chart-point")
            pw.expect(points).to_have_count(2)
            points.first.focus()
            pw.expect(plank.get_by_role("tooltip")).to_contain_text("1:00")
            assert "Set 1" not in plank.get_by_role("tooltip").inner_text()
            points.last.focus()
            pw.expect(plank.get_by_role("tooltip")).to_contain_text("Set 1: 1:02")
            page.goto(base + f"/people/{person}/history/{ids[0]}")
            pw.expect(
                page.locator(".measurement").filter(has_text="Recorded duration: 1:00")
            ).to_contain_text("Recorded duration: 1:00")
            assert "Inferred" not in page.locator("main").inner_text()
            page.get_by_role("link", name="Correct saved workout", exact=True).click()
            page.get_by_label("Set 1 reps", exact=True).fill("9")
            page.locator('[name="confirm"]').check()
            page.get_by_role("button", name="Apply correction", exact=True).click()
            pw.expect(
                page.locator(".measurement").filter(has_text="Recorded duration: 1:00")
            ).to_have_count(1)
            pw.expect(page.locator(".audit-record")).to_contain_text(
                "Set 1 repetitions: 12 → 9"
            )
            page.goto(base + f"/people/{person}")
            assert (
                "Monday-based calendar weeks." not in page.locator("main").inner_text()
            )
            page.get_by_role("button", name="Start workout", exact=False).first.click()
            if "/weigh-in" in page.url:
                page.get_by_role("button", name="Skip", exact=True).click()
            pw.expect(page.locator("#workout-form")).to_be_visible()
            pw.expect(page.locator(".last-performed")).to_contain_text(
                "Latest: 40 lbs - Reps: 12-12-12"
            )
            assert "Record the value you enter" not in page.locator("main").inner_text()
            pw.expect(page.get_by_label("Set 1 reps", exact=True)).to_have_value("")
            pw.expect(page.get_by_label("Set 2 reps", exact=True)).to_have_value("")
            page.get_by_label("Weight (lb)", exact=True).fill("22.5")
            page.get_by_label("Set 1 reps", exact=True).fill("0")
            pw.expect(page.locator("#save-status")).to_have_text("✓ Saved")
            pw.expect(page.get_by_label("Set 1 reps", exact=True)).to_be_focused()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            browser.close()
    finally:
        server.shutdown()
        thread.join(5)
        server.server_close()
