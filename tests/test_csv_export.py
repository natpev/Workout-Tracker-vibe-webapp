# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Synthetic effective-history CSV layout, ownership, quoting and no-write checks."""

from archive_inputs import catalog as source_catalog
import csv
from io import StringIO
from unittest.mock import patch
import pytest
from workout_tracker import create_app, catalog as c, history as h
from workout_tracker.storage import database_session
from workout_tracker.csv_export import wide_csv, spreadsheet_text
from test_phase9 import phase9_root
from native_workflows import mixed, past, correction as correction_payload
from workout_tracker.migrations import migrate_storage
from test_phase8_deletion import token


def rows(text):
    """Parse with the standard CSV reader, including a possible Excel UTF-8 BOM."""
    return list(csv.reader(StringIO(text.lstrip("\ufeff"))))


@pytest.fixture
def csv_data(phase9_root):
    """Mix zero, truncated decimals, skipped actuals and two same-date workouts."""
    root = phase9_root
    migrate_storage(root, 16)
    with database_session(root, write=True) as db:
        a, b, r, item = mixed(db)
        weight = db.execute(
            "SELECT exercise_id FROM routine_exercises WHERE id=?", (item,)
        ).fetchone()[0]
        timed = db.execute(
            "SELECT exercise_id FROM routine_exercises WHERE capabilities=4"
        ).fetchone()[0]
        one = past(db, a, r, "2020-01-01", (0, [12, 12, 0]), (None, [45, 45, 45]))
        two = past(db, a, r, "2020-01-01", ("40.99", [12, 10, 8]), (None, [None] * 3))
        source_catalog.update_entry(
            db,
            a,
            r,
            item,
            dict(
                capabilities=3,
                weight_basis="per_side",
                target_sets="4",
                target_reps="8",
            ),
        )
        three = past(db, a, r, "2021-01-01", ("42.56", [8] * 4), (None, [60, 60, 60]))
        h.correct(db, a, three, correction_payload(db, a, three, weight_0="45.99"))
    return root, a, b, r, weight, timed, one, two, three


def test_wide_columns_zero_skips_prescriptions_corrections_and_chronology(csv_data):
    """One workout per row; actual NULL stays blank and historical targets stay exact."""
    root, a, b, r, weight, timed, one, two, three = csv_data
    with database_session(root) as db:
        before = "\n".join(db.iterdump())
        data = rows(wide_csv(db, a, {}, [weight, timed]))
        assert data[0][:4] == ["Date", "Time", "Routine", "Workout ID"]
        assert len(data[0]) == 11
        assert all("Bench (Per Hand / Side)" in label for label in data[0][4:8])
        assert [label.split(" — ")[-1] for label in data[0][4:]] == [
            "Weight (lb)",
            "Historical Prescription",
            "Actual Repetitions by Set",
            "Set Statuses",
            "Historical Prescription",
            "Actual Durations by Set",
            "Set Statuses",
        ]
        assert len(data) == 4 and [row[0] for row in data[1:]] == [
            "2020-01-01",
            "2020-01-01",
            "2021-01-01",
        ]
        done = "completed; completed; completed"
        assert data[1][4:] == [
            "0",
            "3 sets × 12 reps",
            "12; 12; 0",
            done,
            "3 sets · 0:45 per set",
            "0:45; 0:45; 0:45",
            done,
        ]
        assert data[2][4:] == [
            "40.9",
            "3 sets × 12 reps",
            "12; 10; 8",
            done,
            "3 sets · 0:45 per set",
            "; ; ",
            "skipped; skipped; skipped",
        ]
        assert data[3][4:] == [
            "45.9",
            "4 sets × 8 reps",
            "8; 8; 8; 8",
            done + "; completed",
            "3 sets · 0:45 per set",
            "1:00; 1:00; 1:00",
            done,
        ]
        assert (
            len({row[3] for row in data[1:]}) == 3
            and "\n".join(db.iterdump()) == before
        )
        single = rows(
            wide_csv(db, a, {"from": "2021-01-01", "to": "2021-01-01"}, [weight])
        )
        assert len(single) == 2 and len(single[0]) == 8 and single[1][4] == "45.9"
        with pytest.raises(c.ValidationError):
            wide_csv(db, b, {}, [weight])
        with pytest.raises(c.ValidationError):
            wide_csv(db, a, {}, [])
        with pytest.raises(c.ValidationError):
            wide_csv(db, a, {"from": "2022-01-01"}, [weight])


def test_missing_exercise_blanks_and_duplicate_occurrences(csv_data):
    """An absent exercise has two blanks; repeated rows never overwrite one another."""
    root, a, b, r, weight, timed, one, two, three = csv_data
    with database_session(root, write=True) as db:
        source_catalog.add_entry(
            db,
            a,
            r,
            dict(
                exercise_id=weight,
                capabilities=3,
                weight_basis="per_side",
                target_sets="2",
                target_reps="15",
            ),
        )
        past(db, a, r, "2022-01-01", (50, [8] * 4), (None, [None] * 3), (20, [15, 15]))
        data = rows(wide_csv(db, a, {}, [weight]))
        assert "occurrence 2" in data[0][8] and data[1][8:] == [""] * 4
        assert data[-1][4:7] == ["50", "4 sets × 8 reps", "8; 8; 8; 8"]
        assert data[-1][8:11] == ["20", "2 sets × 15 reps", "15; 15"]


def test_distinct_same_names_mixed_types_and_csv_escaping(csv_data):
    """Synthetic snapshots remain ID-distinct; no library reconciliation runs."""
    root, a, b, r, weight, timed, one, two, three = csv_data
    with database_session(root) as db:
        original = h.listing(db, a, {})
        # A read-layer fixture models historical matching names without changing
        # real definitions, investigating orphan data, or bypassing DB guards.
        for _, entries in original:
            for entry in entries:
                entry["name"] = 'Bench, "quoted"'
        names = {weight: 'Bench, "quoted"', timed: 'Bench, "quoted"'}
        with (
            patch(
                "workout_tracker.exercise_listing.ordering",
                return_value=([], names, set()),
            ),
            patch("workout_tracker.csv_export.h.listing", return_value=original),
        ):
            text = wide_csv(db, a, {}, [weight, timed])
            data = rows(text)
            assert weight in data[0][4] and timed in data[0][9] and '""quoted""' in text
            assert "Weight (lb)" in data[0][4] and "Duration" in data[0][9]


@pytest.mark.parametrize(
    "value",
    [
        "=SUM(A1:A2)",
        "+cmd",
        "-formula",
        "@SUM(1)",
        "  =cmd",
        "\ttext",
        "\rtext",
        "\ntext",
    ],
)
def test_spreadsheet_formula_text_is_inert(value):
    """Potential spreadsheet commands are exported as explicit text, never formulas."""
    assert spreadsheet_text(value) == "'" + value
    assert spreadsheet_text("0") == "0" and spreadsheet_text("40.9") == "40.9"


def test_csv_http_errors_keep_filters_and_download_is_utf8(csv_data):
    """Invalid choices stay inline; successful GET downloads with proper headers/BOM."""
    root, a, b, r, weight, timed, one, two, three = csv_data
    client = create_app(
        {"TESTING": True, "WORKOUT_DATA_ROOT": root, "WORKOUT_TIMEZONE": "UTC"}
    ).test_client()
    path = f"/people/{a}/progress.csv"
    response = client.get(path, query_string={"range": "all"})
    assert (
        response.status_code == 400 and b"Select at least one exercise" in response.data
    )
    response = client.get(
        path,
        query_string={
            "range": "custom",
            "from": "2021-01-01",
            "to": "2020-01-01",
            "export_exercise": weight,
        },
    )
    assert (
        response.status_code == 400
        and weight.encode() in response.data
        and b"2021-01-01" in response.data
    )
    response = client.get(
        path, query_string={"range": "all", "export_exercise": weight}
    )
    assert (
        response.status_code == 200
        and response.mimetype == "text/csv"
        and response.data.startswith(b"\xef\xbb\xbf")
    )
    assert (
        'attachment; filename="workout-progress-'
        in response.headers["Content-Disposition"]
    )
    assert len(rows(response.data.decode("utf-8-sig"))) == 4


def test_capability_changes_and_basis_keep_incompatible_columns_separate(csv_data):
    """One permanent ID can have historical Weight and Time configurations safely."""
    root, a, b, r, weight, timed, one, two, three = csv_data
    with database_session(root, write=True) as db:
        item = db.execute(
            "SELECT id FROM routine_exercises WHERE exercise_id=? AND routine_id=?",
            (weight, r),
        ).fetchone()[0]
        source_catalog.update_entry(
            db,
            a,
            r,
            item,
            dict(capabilities=4, target_sets="2", minutes="1", seconds="0"),
            confirmed_type_change=True,
        )
        past(db, a, r, "2022-01-01", (None, [120, 120]), (None, [None] * 3))
        data = rows(wide_csv(db, a, {}, [weight]))
        assert (
            len(data[0]) == 11
            and "Duration" in data[0][9]
            and "Weight (lb)" in data[0][4]
        )
        assert data[1][4:6] == ["0", "3 sets × 12 reps"] and data[1][8:] == [""] * 3
        assert data[-1][4:8] == [""] * 4 and data[-1][8:10] == [
            "2 sets · 1:00 per set",
            "2:00; 2:00",
        ]


def test_csv_formula_injection_in_headers_and_routine_fields(csv_data):
    """Real CSV construction protects both header and row text without losing numbers."""
    root, a, b, r, weight, timed, one, two, three = csv_data
    with database_session(root) as db:
        source = h.listing(db, a, {})
        for parent, _ in source:
            parent["routine_name"] = '\t=HYPERLINK("evil")'
        with (
            patch(
                "workout_tracker.exercise_listing.ordering",
                return_value=([], {weight: "=1+2"}, set()),
            ),
            patch("workout_tracker.csv_export.h.listing", return_value=source),
        ):
            data = rows(wide_csv(db, a, {}, [weight]))
            assert data[0][4].startswith("'=1+2") and data[1][2].startswith("'\t=")
            assert data[1][4] == "0"


def test_known_time_and_chart_filter_do_not_override_export_selection(csv_data):
    """Export selection is independent of a single chart filter; known clocks use HH:mm."""
    root, a, b, r, weight, timed, one, two, three = csv_data
    with database_session(root, write=True) as db:
        h.correct(db, a, one, correction_payload(db, a, one, workout_time="23:59"))
    client = create_app({"TESTING": True, "WORKOUT_DATA_ROOT": root}).test_client()
    response = client.get(
        f"/people/{a}/progress.csv",
        query_string={"range": "all", "exercise": weight, "export_exercise": timed},
    )
    assert response.status_code == 200
    data = rows(response.data.decode("utf-8-sig"))
    by_id = {row[3]: row for row in data[1:]}
    assert "Duration" in data[0][5] and not any("Weight" in field for field in data[0])
    assert by_id[one][1] == "23:59" and by_id[two][1] == ""
    assert data[1][3] == two and data[2][3] == one


def test_selected_exercise_without_range_records_keeps_blank_columns(csv_data):
    """Choosing two exercises never silently drops one that is absent in this range."""
    root, a, b, r, weight, timed, one, two, three = csv_data
    with database_session(root, write=True) as db:
        other = c.create_routine(db, a, "Other")
        item = source_catalog.add_entry(
            db,
            a,
            other,
            dict(
                name="Curl",
                capabilities=3,
                weight_basis="per_side",
                target_sets="2",
                target_reps="15",
            ),
        )
        curl = c.entry(db, a, other, item)["exercise_id"]
        past(db, a, other, "2023-01-01", (20, [15, 15]))
        data = rows(
            wide_csv(db, a, {"from": "2020-01-01", "to": "2020-12-31"}, [weight, curl])
        )
        assert (
            len(data) == 3
            and len(data[0]) == 12
            and "Curl" in data[0][8]
            and "Weight (lb)" in data[0][8]
        )
        assert all(row[8:] == [""] * 4 for row in data[1:])
