# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""History services called by routes with an existing locked SQLite connection.

Native history reads the current results without reconstructing corrections.
Keep the local occurrence independent of when the entry was created.
Original values and revision images are available separately for audit.
"""

from datetime import date, datetime, time, timezone
import json
import re
from zoneinfo import ZoneInfo

from . import catalog as c, workouts as w
from . import history_index, native_history as native


def json_text(value):
    """Serialize exact integers and NULLs deterministically for audit comparisons."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def parse_date(value):
    """Validate canonical ISO calendar dates from untrusted browser fields."""
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value
    ):
        raise c.ValidationError("Choose a valid workout date.")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise c.ValidationError("Choose a valid workout date.") from error


def occurrence(day, clock, zone, fold=""):
    """Validate a past local date and optional time; never invent an unknown time.

    DST gaps are rejected. Repeated-hour times require an explicit earlier/later
    choice. Return local date/time plus an aware UTC instant only when known.
    """
    chosen = parse_date(day)
    local_now = w.now().astimezone(ZoneInfo(zone))
    if chosen > local_now.date():
        raise c.ValidationError("Workout date cannot be in the future.")
    if not clock:
        return day, None, None
    if not re.fullmatch(r"[0-9]{2}:[0-9]{2}(?::[0-9]{2})?", clock):
        raise c.ValidationError("Enter a valid time, or leave it blank if unknown.")
    try:
        naive = datetime.combine(chosen, time.fromisoformat(clock))
    except ValueError as error:
        raise c.ValidationError("Enter a valid workout time.") from error
    z = ZoneInfo(zone)
    candidates = []
    for f in (0, 1):
        candidate = naive.replace(tzinfo=z, fold=f)
        if (
            candidate.astimezone(timezone.utc).astimezone(z).replace(tzinfo=None)
            == naive
        ):
            candidates.append(candidate)
    if not candidates:
        raise c.ValidationError(
            "That local time does not exist because clocks changed. Choose another time."
        )
    ambiguous = len({item.utcoffset() for item in candidates}) > 1
    if ambiguous and fold not in ("0", "1"):
        raise c.ValidationError(
            "This time occurred twice. Choose the earlier or later occurrence."
        )
    stamp = naive.replace(tzinfo=z, fold=int(fold) if ambiguous else 0)
    if stamp.astimezone(timezone.utc) > w.now().astimezone(timezone.utc):
        raise c.ValidationError("Workout time cannot be in the future.")
    return day, stamp.strftime("%H:%M:%S"), stamp.astimezone(timezone.utc).isoformat()


def original(db, person_id, identity):
    """Read one completed source and its snapshotted entries under owner checks."""
    parent, rows = native.read(db, person_id, identity)
    first = db.execute(
        "SELECT before_json FROM workout_corrections WHERE workout_id=? AND revision=1",
        (identity,),
    ).fetchone()
    if first:
        values = json.loads(first[0])
        native.validate_state(parent, rows, values)
        for row, item in zip(rows, values.pop("entries"), strict=True):
            row.update(item)
        parent.update(values, correction_revision=0)
        parent["workout_time"] = native.clock(parent["occurred_at"], parent["timezone"])
    return parent, rows


def effective(db, person_id, identity):
    """Read current measurements, including the latest committed correction."""
    return native.read(db, person_id, identity)


def audit(db, person_id, identity):
    """Read immutable before/after values, ordered by correction sequence."""
    parent, _ = original(db, person_id, identity)
    result = [
        dict(
            row,
            before=json.loads(row["before_json"]),
            after=json.loads(row["after_json"]),
        )
        for row in db.execute(
            "SELECT * FROM workout_corrections WHERE person_id=? AND workout_id=? ORDER BY revision",
            (person_id, identity),
        )
    ]
    for row in result:
        transitions = [
            dict(r)
            for r in db.execute(
                "SELECT a.before_basis,a.after_basis,t.created_at FROM basis_assignments a JOIN basis_transitions t ON t.id=a.transition_id WHERE a.correction_id=?",
                (row["id"],),
            )
        ]
        if transitions:
            row["basis_transitions"] = transitions
    for audit_row in result:
        for key in ("before", "after"):
            item = audit_row[key]
            item["workout_time"] = native.clock(item["occurred_at"], parent["timezone"])
    return result


def chronology(parent):
    """Order by occurrence, not entry time; unknown times sort before known times that day."""
    clock = history_index.utc_key(parent["occurred_at"])
    return parent["workout_date"], clock, parent["entered_at"], parent["id"]


def all_completed(db, person_id):
    """One native bulk read for all live and manually entered workouts."""
    c.person(db, person_id, archived=True)
    return native.read(db, person_id)


def filters(values):
    """Validate date filters once; lexical comparisons are safe for ISO dates."""
    start = values.get("from", "")
    end = values.get("to", "")
    if start:
        parse_date(start)
    if end:
        parse_date(end)
    if start and end and start > end:
        raise c.ValidationError("Start date must not be after end date.")
    return start, end, values.get("routine", ""), values.get("exercise", "")


def listing(db, person_id, values, *, completed=None):
    """Filter effective sessions by date, original routine identity and exercise identity."""
    start, end, routine, exercise = filters(values)
    return [
        (parent, rows)
        for parent, rows in (
            all_completed(db, person_id) if completed is None else completed
        )
        if (not start or parent["workout_date"] >= start)
        and (not end or parent["workout_date"] <= end)
        and (not routine or parent["routine_id"] == routine)
        and (not exercise or any(row["exercise_id"] == exercise for row in rows))
    ]


def choices(db, person_id):
    """Include retained snapshots, even when the original routine was deleted."""
    c.person(db, person_id, archived=True)
    return history_index.choices(db, person_id)


def page(db, person_id, values, number):
    """Load at most one page of effective results, with one extra ID for Next."""
    from .pagination import PAGE_SIZE

    c.person(db, person_id, archived=True)
    start, end, routine, exercise = filters(values)
    ids = list(
        history_index.ordered_ids(
            db,
            person_id,
            start=start,
            end=end,
            routine=routine,
            exercise=exercise,
            limit=PAGE_SIZE + 1,
            offset=(number - 1) * PAGE_SIZE,
        )
    )
    return native.read(db, person_id, page_ids=ids[:PAGE_SIZE]), len(ids) > PAGE_SIZE


def find_completed(completed, identity):
    """Reuse a selected person's already-loaded lifetime results on detail pages."""
    for parent, rows in completed:
        if parent["id"] == identity:
            return parent, rows
    raise c.MissingRecord("Completed workout not found for this person.")


def chart_series(db, person_id, values, *, completed=None):
    """Prepare separate series per permanent ID, axis, unit and basis, including zero.

    NULL rows are retained as skipped table records and excluded from numerical
    points and maxima. Target sets never multiply actual performance.
    """
    groups = {}
    for parent, rows in reversed(listing(db, person_id, values, completed=completed)):
        for row in rows:
            if values.get("exercise") and row["exercise_id"] != values["exercise"]:
                continue
            from .measurement_charts import append_series

            append_series(groups, parent, row)
    for key, series in groups.items():
        counterpart = groups.get(
            (*key[:-1], "time" if key[-1] == "weight" else "weight")
        )
        series["combined"] = bool(
            counterpart and (series["paired"] or counterpart["paired"])
        )
    for series in groups.values():
        points = series["points"]
        if not points:
            continue
        low = min(p["xday"] for p in points)
        high = max(p["xday"] for p in points)
        target = next(iter(series["targets"])) if len(series["targets"]) == 1 else None
        top = max(max(p["raw"] for p in points), target or 0) or 1
        series["target_y"] = 220 - target / top * 180 if target is not None else None
        series["target_label"] = (
            f"{target // 60}:{target % 60:02d}" if target is not None else None
        )
        for point in points:
            point["x"] = 130 + (point["xday"] - low) / (high - low or 1) * 530
            point["y"] = 220 - point["raw"] / top * 180
        series["line"] = " ".join(f"{p['x']:.2f},{p['y']:.2f}" for p in points)
        series["top_label"] = (
            f"{top // 10}.{top % 10} lb"
            if series["kind"] == "weight"
            else f"{top // 60}:{top % 60:02d}"
        )
    return list(groups.values())


def _day_fraction(clock):
    """Place known clock times within a day; unknown times are labeled as unknown."""
    if not clock:
        return 0
    parts = [int(part) for part in clock.split(":")]
    return (
        parts[0] * 3600 + parts[1] * 60 + (parts[2] if len(parts) > 2 else 0)
    ) / 86400


def prepare(db, person_id, routine_id, values, zone):
    """Capture a native preparing session without displacing the live draft."""
    day, _, stamp = occurrence(
        w.field(values, "workout_date"),
        w.field(values, "workout_time"),
        zone,
        w.field(values, "fold"),
    )
    return native.snapshot(db, person_id, routine_id, zone, (day, stamp))


def prepared(db, person_id, form_id):
    """Read only an owned manual session, including a completed retry."""
    current = w.session(db, person_id, form_id)
    if current["source"] != "historical":
        raise c.MissingRecord("Historical workout not found.")
    return native.read(db, person_id, form_id, current["status"])


def measurement_fields(row, values, index):
    """Map indexed form names to the live per-set parser."""
    fields = {key: values.get(f"{key}_{index}", "") for key in ("weight", "increase")}
    for number in range(row["target_sets"]):
        for field in ("reps", "minutes", "seconds", "status"):
            fields[f"{field}_{number}"] = values.get(f"{field}_{index}_{number}", "")
    return fields


def entered_measurements(rows, values):
    from .measurements import parse

    results = [
        dict(
            parse(row, measurement_fields(row, values, i), complete=True), id=row["id"]
        )
        for i, row in enumerate(rows)
    ]
    if not w.count_performed(results) and values.get("confirm_all_skipped") != "yes":
        raise w.AllSkipped("Confirm saving an entirely skipped workout.")
    return results


def complete_historical(db, person_id, form_id, values):
    """Finalize the same preparation ID. A duplicate POST never adds a session."""
    form, rows = prepared(db, person_id, form_id)
    if form["status"] != "completed":
        native.save_results(db, entered_measurements(rows, values))
        native.complete(db, person_id, form_id, "preparing")
    return form_id


def validate_chain(db, person_id, identity):
    return native.validate_chain(db, *native.read(db, person_id, identity))


def corrected_occurrence(parent, values):
    """Check consent and revision before handling local clock precision."""
    if values.get("confirm") != "yes":
        raise c.ValidationError("Confirm the correction before applying it.")
    if values.get("correction_revision") != str(parent["correction_revision"]):
        raise w.RevisionConflict(
            "This workout was corrected in another page. Reload before applying changes."
        )
    day, clock, stamp = occurrence(
        w.field(values, "workout_date"),
        w.field(values, "workout_time"),
        parent["timezone"],
        w.field(values, "fold"),
    )
    # The UI edits clock minutes only. An unchanged displayed minute must not
    # erase original seconds/microseconds during a measurement-only correction.
    if (
        len(w.field(values, "workout_time")) == 5
        and day == parent["workout_date"]
        and clock
        and parent["workout_time"]
        and clock[:5] == parent["workout_time"][:5]
        and stamp
        and parent["occurred_at"]
    ):
        if datetime.fromisoformat(stamp).replace(
            second=0, microsecond=0
        ) == datetime.fromisoformat(parent["occurred_at"]).replace(
            second=0, microsecond=0
        ):
            clock, stamp = parent["workout_time"], parent["occurred_at"]
    same_instant = (stamp is None and parent["occurred_at"] is None) or (
        stamp is not None
        and parent["occurred_at"] is not None
        and datetime.fromisoformat(stamp).replace(microsecond=0)
        == datetime.fromisoformat(parent["occurred_at"]).replace(microsecond=0)
    )
    if (
        day == parent["workout_date"]
        and clock == parent["workout_time"]
        and same_instant
    ):
        # Preserve native fractional seconds only when the chosen instant is
        # unchanged. A repeated-hour fold change must retain its new UTC instant.
        stamp = parent["occurred_at"]
    return day, clock, stamp


def correct(db, person_id, identity, values):
    """Compare against the verified latest state, then append and materialize."""
    parent, rows = effective(db, person_id, identity)
    native.validate_chain(db, parent, rows)
    day, _, stamp = corrected_occurrence(parent, values)
    after = dict(
        workout_date=day, occurred_at=stamp, entries=entered_measurements(rows, values)
    )
    if after == native.state(parent, rows):
        raise c.ValidationError("No corrected values were changed.")
    return native.revise(db, parent, rows, after)


def previous_comparable(db, person_id, parent, entry):
    """Retain distinct last-session and last-performed results across skips."""
    latest, performed = history_index.previous_ids(db, person_id, parent, entry)
    loaded = {}

    def occurrence(key):
        if key is None:
            return None
        session_id, entry_id = key
        if session_id not in loaded:
            loaded[session_id] = effective(db, person_id, session_id)
        workout, rows = loaded[session_id]
        row = next(row for row in rows if row["id"] == entry_id)
        return dict(row, workout_date=workout["workout_date"])

    return occurrence(latest), occurrence(performed)
