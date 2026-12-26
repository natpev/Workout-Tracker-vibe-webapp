# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Read-only paper-style CSV from validated, person-owned effective history.

The caller supplies its locked connection and validated date bounds. This module
writes only an in-memory CSV; no workout, prescription or identity is changed.
"""

import csv
from io import StringIO
from collections import Counter
from . import catalog as c, history as h


def spreadsheet_text(value):
    """Quote formula-like user text with an apostrophe before CSV escaping."""
    text = str(value)
    if text.startswith(("\t", "\r", "\n")) or text.lstrip().startswith(
        ("=", "+", "-", "@")
    ):
        return "'" + text
    return text


def duration(value):
    """Render integer seconds as total minutes:two-digit seconds, never set totals."""
    return f"{value // 60}:{value % 60:02d}"


def weight(value):
    """Render exact stored tenths; retain zero and avoid floating-point rounding."""
    return str(value // 10) if value % 10 == 0 else f"{value // 10}.{value % 10}"


def group_key(row):
    """The same definition can have several historical capability combinations."""
    return (row["exercise_id"], row["capabilities"], row["unit"], row["weight_basis"])


def column_labels(caps):
    """Keep weight separate from the results of individual sets."""
    labels = []
    if caps & 1:
        labels.append("Weight (lb)")
    labels.append("Historical Prescription")
    if caps & 2:
        labels.append("Actual Repetitions by Set")
    if caps & 4:
        labels.append("Actual Durations by Set")
    labels.append("Set Statuses")
    return labels


def result_cells(row):
    """Empty cells keep their positions, including skips between completed sets."""
    caps = row["capabilities"]
    cells = []
    if caps & 1:
        measured = row["actual_weight_tenths_lb"]
        cells.append("" if measured is None else weight(measured))
    target = f"{row['target_sets']} sets"
    if caps & 2:
        target += f" × {row['target_reps']} reps"
    if caps & 4:
        target += f" · {duration(row['target_duration_seconds'])} per set"
    cells.append(target)
    for bit, field, format_value in (
        (2, "actual_reps", str),
        (4, "actual_duration_seconds", duration),
    ):
        if caps & bit:
            cells.append(
                "; ".join(
                    "" if item[field] is None else format_value(item[field])
                    for item in row["sets"]
                )
            )
    cells.append("; ".join(item["status"] for item in row["sets"]))
    return cells


def wide_csv(db, person_id, filters, selected):
    """One row per workout with a column group for each occurrence of an exercise."""
    from .measurement_rules import label as basis_label
    from .measurements import label as capability_label
    from .exercise_listing import ordering

    completed = h.all_completed(db, person_id)
    _, names, _ = ordering(db, person_id, completed)
    selected = list(dict.fromkeys(selected))
    if not selected:
        raise c.ValidationError("Select at least one exercise to export.")
    if any(identity not in names for identity in selected):
        raise c.ValidationError("Choose recorded exercises belonging to this person.")
    bounds = {key: filters.get(key, "") for key in ("from", "to")}
    workouts = sorted(
        h.listing(db, person_id, bounds, completed=completed),
        key=lambda pair: h.chronology(pair[0]),
    )
    keys = set()
    records = []
    for parent, rows in workouts:
        cells = {}
        repeats = Counter()
        for row in rows:
            if row["exercise_id"] not in selected:
                continue
            group = group_key(row)
            repeats[group] += 1
            key = (*group, repeats[group])
            cells[key] = result_cells(row)
            keys.add(key)
        if cells:
            records.append((parent, cells))
    if not records:
        raise c.ValidationError(
            "No completed workouts match these exercises and dates. Choose another range or selection."
        )
    # Keep selected exercises as blank column groups even when none of this
    # range's workouts included them. Prefer captured configurations; a never-
    # recorded ID gets headings only from its defaults, never fabricated values.
    # No out-of-range data rows are added.
    absent = set(selected) - {key[0] for key in keys}
    if absent:
        for _, rows in completed:
            repeats = Counter()
            for row in rows:
                if row["exercise_id"] not in absent:
                    continue
                group = group_key(row)
                repeats[group] += 1
                keys.add((*group, repeats[group]))
    missing = set(selected) - {key[0] for key in keys}
    if missing:
        for preset in db.execute(
            "SELECT exercise_id, capabilities, unit, weight_basis FROM exercise_defaults"
        ):
            if preset["exercise_id"] in missing:
                keys.add((*group_key(preset), 1))
    # Names label columns only; full IDs disambiguate matching names without
    # merging or repairing any definitions. Measurements use captured groups.
    duplicates = Counter(names[identity].casefold() for identity in selected)
    rank = {identity: index for index, identity in enumerate(selected)}
    ordered = sorted(
        keys, key=lambda key: (rank[key[0]], key[1], key[2] or "", key[3], key[4])
    )
    header = ["Date", "Time", "Routine", "Workout ID"]
    for identity, caps, unit, basis, slot in ordered:
        label = names[identity]
        if duplicates[label.casefold()] > 1:
            label += " [" + identity + "]"
        if basis != "not_configured":
            label += f" ({basis_label(basis)})"
        label += f" ({capability_label(caps)}; per-set)"
        if slot > 1:
            label += f" [occurrence {slot}]"
        labels = column_labels(caps)
        header.extend(label + " — " + part for part in labels)
    buffer = StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow([spreadsheet_text(cell) for cell in header])
    for parent, cells in records:
        row = [
            parent["workout_date"],
            (parent["workout_time"] or "")[:5],
            parent["routine_name"],
            parent["id"],
        ]
        for key in ordered:
            row.extend(cells.get(key, ("",) * len(column_labels(key[1]))))
        writer.writerow([spreadsheet_text(cell) for cell in row])
    return buffer.getvalue()
