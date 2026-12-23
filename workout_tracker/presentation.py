# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Shared 24-hour presentation filters; stored timestamps retain full precision.

Templates use clock for workout HH:mm and timestamp for UTC diagnostics with
seconds. Duration formatting is separate and never interprets exercise seconds
as a wall-clock time. Snapshot IANA zones remain owned by the history services.
"""

from datetime import datetime


def clock(value):
    """Render an existing normalized workout clock as HH:mm, or empty if unknown."""
    return str(value)[:5] if value else ""


def timestamp(value):
    """Render ISO timestamps in explicit 24-hour form without changing the instant."""
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.strftime("%Y-%m-%d %H:%M:%S %Z")
    except ValueError:
        return str(value)


def workout_timestamp(value):
    """Render a workout instant at minute precision, retaining its explicit zone."""
    if not value:
        return ""
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime(
            "%Y-%m-%d %H:%M %Z"
        )
    except ValueError:
        return str(value)


def correction_changes(before, after):
    """Explain only recorded changes without inventing unknown legacy set status."""
    changes = []

    def add(label, old, new, render=str):
        if old == new:
            return
        left = "Not recorded" if old is None else render(old)
        right = "Not recorded" if new is None else render(new)
        changes.append(f"{label}: {left} → {right}")

    def weight(tenths):
        return f"{tenths // 10}.{tenths % 10} lb"

    def duration(seconds):
        return f"{seconds // 60}:{seconds % 60:02}"

    add(
        "Weight",
        before["actual_weight_tenths_lb"],
        after["actual_weight_tenths_lb"],
        weight,
    )
    add(
        "Duration",
        before.get("actual_duration_seconds"),
        after.get("actual_duration_seconds"),
        duration,
    )
    add(
        "Increase next time",
        before["increase_next_time"],
        after["increase_next_time"],
        lambda value: "Yes" if value == 1 else "No",
    )
    if "sets" in before:
        for number, (old, new) in enumerate(zip(before["sets"], after["sets"]), 1):
            add(f"Set {number} status", old["status"], new["status"])
            add(f"Set {number} repetitions", old["actual_reps"], new["actual_reps"])
            add(
                f"Set {number} duration",
                old["actual_duration_seconds"],
                new["actual_duration_seconds"],
                duration,
            )
    else:
        from itertools import zip_longest

        pairs = zip_longest(
            before.get("actual_reps") or (), after.get("actual_reps") or ()
        )
        for number, (old, new) in enumerate(pairs, 1):
            add(f"Set {number} repetitions", old, new)
    return changes


def normalized_audit_display(original_rows, revisions):
    """Project new correction extensions for display, leaving saved audit JSON intact."""
    from copy import deepcopy
    from .normalized_history import derive
    result = deepcopy(revisions)
    for revision in result:
        if not any("normalized" in row for row in revision["after"]["entries"]):
            continue
        for side in ("before", "after"):
            for source, measured in zip(original_rows, revision[side]["entries"]):
                if source.get("capabilities") is None:
                    # New audit states already contain durable set results. Only
                    # the first pre-conversion before-state needs its retained adapter.
                    value = measured.get("normalized") or derive(dict(source, **measured))
                    measured["sets"] = value["sets"]
    return result
