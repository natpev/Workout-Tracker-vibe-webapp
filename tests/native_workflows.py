# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Native fixtures for browser and HTTP tests. Supply every result explicitly."""

from workout_tracker import catalog, history
from workout_tracker.historical_forms import values_for_rows
from workout_tracker.presentation import clock


def mixed(
    db, names=("A", "B"), routine_name="Mixed", bench="Bench", note="Original note"
):
    """Two people, one independent routine, two shared definitions."""
    owner = catalog.create_person(db, names[0])
    other = catalog.create_person(db, names[1])
    routine = catalog.create_routine(db, owner, routine_name)
    item = catalog.add_entry(
        db,
        owner,
        routine,
        dict(
            name=bench,
            capabilities=3,
            target_sets="3",
            target_reps="12",
            weight_basis="per_side",
            notes=note,
        ),
    )
    catalog.add_entry(
        db,
        owner,
        routine,
        dict(name="Plank", capabilities=4, target_sets="3", seconds="45"),
    )
    return owner, other, routine, item


def past(db, person, routine, day, *measurements):
    """Each exercise is (weight, reps or seconds by set). None means skipped."""
    form = history.prepare(
        db, person, routine, dict(workout_date=day, workout_time=""), "UTC"
    )
    _, rows = history.prepared(db, person, form)
    values = {}
    for i, (row, (weight, results)) in enumerate(zip(rows, measurements, strict=True)):
        if weight is not None:
            values[f"weight_{i}"] = str(weight)
        assert len(results) == row["target_sets"]
        for j, value in enumerate(results):
            values[f"status_{i}_{j}"] = "skipped" if value is None else "completed"
            if value is not None:
                field = {3: "reps", 4: "seconds", 5: "seconds"}[row["capabilities"]]
                values[f"{field}_{i}_{j}"] = str(value)
    return history.complete_historical(db, person, form, values)


def correction(db, person, identity, **changes):
    parent, rows = history.effective(db, person, identity)
    values = values_for_rows(parent, rows, True, clock)
    values.update(confirm="yes", **changes)
    return values


def carry(db):
    """Combined exercise with one matching Library and routine prescription."""
    owner = catalog.create_person(db, "A")
    other = catalog.create_person(db, "B")
    routine = catalog.create_routine(db, owner, "Carry")
    exercise = catalog.create_definition(
        db,
        owner,
        "Weighted carry",
        dict(
            capabilities=5,
            target_sets="1",
            minutes="6",
            weight_basis="per_side",
            notes="Walk steadily",
        ),
    )
    item = catalog.add_entry(
        db, owner, routine, dict(exercise_id=exercise, use_library_defaults="yes")
    )
    return owner, other, routine, exercise, item


def mixed_statuses(skipped=False):
    """Manual form with three sets per exercise and a skipped tail on each."""
    return {
        f"status_{i}_{j}": "skipped" if skipped or j else "completed"
        for i in range(2)
        for j in range(3)
    }


def source_lifting_total(workouts):
    """Independent expected pounds from classified pre-set synthetic records."""
    from fractions import Fraction

    tenths = 0
    for _, rows in workouts:
        for row in rows:
            weight = row["actual_weight_tenths_lb"]
            if weight is None:
                continue
            factor = {"total": 1, "per_side": 2}[row["weight_basis"]]
            if row["measurement_type"] == "weight_duration":
                count = row["target_sets"]
            elif row.get("actual_reps") is not None:
                count = sum(row["actual_reps"])
            else:
                count = row["target_reps"] * row["target_sets"]
            tenths += weight * factor * count
    return Fraction(tenths, 10)
