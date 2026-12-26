# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Workout rules called by routes inside an owned, locked SQLite transaction.

Browser -> Flask -> these services -> SQLite. Starts copy complete snapshots;
updates require the last revision; finish saves pending input and status in the
same transaction. Callers own commit/rollback, so failed changes never erase a
previously saved draft. Actual values are integers or SQL NULL, never floats.
"""

from datetime import datetime, timezone
from pathlib import Path
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import catalog
from .storage import StorageError

MAX_INTEGER = 9223372036854775807


class RevisionConflict(catalog.ValidationError):
    """Another browser saved first; the stale page must reload before writing."""


class AllSkipped(catalog.ValidationError):
    """An entirely skipped workout needs an additional explicit acknowledgment."""


def configured_timezone(value=None):
    """Use explicit IANA config or the server's local zone, with UTC fallback.

    Linux /etc/timezone or /etc/localtime supplies a stable zone name including
    DST rules. Do not infer the household server's zone from a browser's zone.
    """
    if not value:
        local = Path("/etc/localtime").resolve().as_posix()
        if "/zoneinfo/" in local:
            value = local.split("/zoneinfo/", 1)[1]
        elif Path("/etc/timezone").is_file():
            value = Path("/etc/timezone").read_text().strip()
        else:
            value = "UTC"
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, TypeError) as error:
        raise StorageError(
            "WORKOUT_TIMEZONE must name an installed IANA timezone."
        ) from error
    return value


def now():
    """Return an aware UTC instant; tests may freeze this without real data."""
    return datetime.now(timezone.utc)


def field(values, name):
    """Accept bounded plain strings from form/JSON data, never implicit coercion."""
    result = values.get(name, "")
    if not isinstance(result, str) or len(result) > 100:
        raise catalog.ValidationError(f"Invalid {name} input.")
    return result.strip()


def weight_tenths(value):
    """Convert exact decimal pounds to tenths by truncation; blank is SQL NULL."""
    if value == "":
        return None
    if not re.fullmatch(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", value):
        raise catalog.ValidationError("Enter a nonnegative weight in pounds.")
    whole, _, fraction = value.partition(".")
    result = int(whole or "0") * 10 + int((fraction + "0")[0])
    if result > MAX_INTEGER:
        raise catalog.ValidationError(
            "Weight exceeds the supported integer-tenths storage limit."
        )
    return result


def duration_seconds(minutes, seconds):
    """Normalize optional minute/second parts while preserving two-blank skips."""
    from .durations import parse_duration

    try:
        return parse_duration(minutes, seconds, MAX_INTEGER)
    except ValueError as error:
        raise catalog.ValidationError(str(error)) from error


class MeasurementError(catalog.ValidationError):
    """Expose safe field messages while leaving invalid pairs uncommitted."""

    def __init__(self, fields):
        """Carry input names for live and historical inline error rendering."""
        self.fields = fields
        super().__init__(" ".join(dict.fromkeys(fields.values())))


def active(db, person_id):
    """Find this person's one draft; the unique partial index is the final guard."""
    return db.execute(
        "SELECT * FROM workout_sessions WHERE person_id=? AND status='draft'",
        (person_id,),
    ).fetchone()


def session(db, person_id, session_id):
    """Read owned sessions even if a person was archived; never cross owners."""
    catalog.person(db, person_id, archived=True)
    row = db.execute(
        "SELECT * FROM workout_sessions WHERE id=? AND person_id=?",
        (session_id, person_id),
    ).fetchone()
    if row is None:
        raise catalog.MissingRecord("Workout not found for this person.")
    return row


def entries(db, person_id, session_id):
    """Read the whole ordered snapshot and verify no exercises are missing."""
    parent = session(db, person_id, session_id)
    from .native_history import read

    return read(db, person_id, session_id, parent["status"])[1]


def start(db, person_id, routine_id, zone):
    """Start once, copying every configuration with blank actual measurements.

    A retry or second start while a draft exists returns that same draft for
    explicit resume/discard. No routine edit can later change copied fields.
    """
    catalog.person(db, person_id)
    catalog.routine(db, person_id, routine_id)
    existing = active(db, person_id)
    if existing:
        return existing["id"], False
    from .native_history import snapshot

    return snapshot(db, person_id, routine_id, zone), True


def revision(parent, value):
    """Reject stale tabs before writes; revisions advance only on committed saves."""
    if (
        not isinstance(value, str)
        or not re.fullmatch("[0-9]{1,19}", value)
        or int(value) != parent["revision"]
    ):
        raise RevisionConflict(
            "This workout changed in another tab. Reload before saving; your unsaved input is still visible."
        )


def update(db, person_id, session_id, values, *, completing=False):
    """Persist actuals and a Next-only navigation checkpoint with revision protection."""
    parent = session(db, person_id, session_id)
    if parent["status"] != "draft":
        raise RevisionConflict(
            "This workout is no longer a draft. Reload to view its final state."
        )
    revision(parent, field(values, "revision"))
    rows = entries(db, person_id, session_id)
    entry_id = field(values, "entry_id")
    current = next((row for row in rows if row["id"] == entry_id), None)
    if current is None:
        raise catalog.MissingRecord(
            "Workout exercise not found in this person's snapshot."
        )
    position = catalog.integer(
        field(values, "current_position"), "Exercise position", 0, len(rows) - 1
    )
    action = field(values, "navigation_action")
    if action not in ("", "next", "back", "jump"):
        raise catalog.ValidationError("Choose a valid workout navigation action.")
    if action == "next" and position != current["position"] + 1:
        raise catalog.ValidationError("Next must move to the following exercise.")
    if action == "back" and position != current["position"] - 1:
        raise catalog.ValidationError("Back must move to the previous exercise.")
    # This existing column is the furthest acknowledged Next destination, not
    # a measurement count. Repeated/revisited Next requests cannot count twice.
    checkpoint = (
        max(parent["current_position"], position)
        if action == "next"
        else parent["current_position"]
    )
    from .measurements import parse

    require = completing or (
        action in ("next", "jump") and position > current["position"]
    )
    result = parse(current, values, complete=require, finalize=completing)
    if current["capabilities"] == 1 and values.get("automatic_sets") == "yes":
        for index in range(current["target_sets"]):
            db.execute(
                "INSERT INTO workout_set_checks VALUES (?,?,?) ON CONFLICT(entry_id,set_index) DO UPDATE SET done=excluded.done",
                (entry_id, index, int(values.get(f"done_{index}") == "yes")),
            )
    db.execute(
        "UPDATE workout_entries SET actual_weight_tenths_lb=?,increase_next_time=? WHERE id=?",
        (result["actual_weight_tenths_lb"], result["increase_next_time"], entry_id),
    )
    for index, row in enumerate(result["sets"]):
        db.execute(
            "UPDATE workout_sets SET status=?,actual_reps=?,actual_duration_seconds=? WHERE entry_id=? AND set_index=?",
            (
                row["status"],
                row["actual_reps"],
                row["actual_duration_seconds"],
                entry_id,
                index,
            ),
        )
    db.execute(
        "UPDATE workout_sessions SET revision=revision+1,current_position=?,updated_at=? WHERE id=? AND person_id=?",
        (checkpoint, now().isoformat(), session_id, person_id),
    )
    return session(db, person_id, session_id)


def count_performed(rows):
    """An exercise contributes once if any of its sets was completed."""
    return sum(
        any(item["status"] == "completed" for item in row["sets"]) for row in rows
    )


def finish(db, person_id, session_id, values):
    """Atomically persist pending input and complete once, retaining every NULL row.

    Completed retry requests return the existing confirmation without another
    session or write. Stale or invalid pending data roll back as a whole.
    """
    parent = session(db, person_id, session_id)
    if parent["status"] == "completed":
        return parent
    parent = update(db, person_id, session_id, values, completing=True)
    rows = entries(db, person_id, session_id)
    from .measurements import finalize_draft, validate
    from .native_history import complete

    if values.get("automatic_sets") == "yes":
        for row in rows:
            finalize_draft(db, row)
        rows = entries(db, person_id, session_id)
    for row in rows:
        validate(row, row["actual_weight_tenths_lb"], row["sets"], complete=True)
    if not count_performed(rows) and values.get("confirm_all_skipped") != "yes":
        raise AllSkipped("Confirm that you want to save an entirely skipped workout.")
    complete(db, person_id, session_id, "draft")
    return session(db, person_id, session_id)


def discard(db, person_id, session_id, values):
    """Discard only an active draft after acknowledgment and a matching revision."""
    parent = session(db, person_id, session_id)
    if parent["status"] != "draft":
        raise RevisionConflict("Only an unfinished workout may be discarded.")
    revision(parent, field(values, "revision"))
    if values.get("confirm") != "yes":
        raise catalog.ValidationError(
            "Acknowledge the discard warning before choosing OK."
        )
    from .deletions import capability
    from .native_audit import verify, after_deletion

    with capability(db):
        archived = db.execute(
            "SELECT 1 FROM migration_evidence WHERE kind='draft' AND source_id=?",
            (session_id,),
        ).fetchone()
        if archived:
            verify(db)
        db.execute(
            "DELETE FROM migration_evidence WHERE kind='draft' AND source_id=?",
            (session_id,),
        )
        if archived:
            after_deletion(db)
        db.execute("DELETE FROM workout_entries WHERE session_id=?", (session_id,))
        db.execute(
            "DELETE FROM workout_sessions WHERE id=? AND person_id=? AND status='draft'",
            (session_id, person_id),
        )


def previous(db, person_id, parent, entry):
    """Keep the latest skip and the most recent performance separate."""
    from .history import previous_comparable

    return previous_comparable(db, person_id, parent, entry)


def display_measurement(entry):
    """Format exact native results, including zero, skipped and incomplete sets."""
    if entry is None:
        return "No previous performance"
    from .csv_export import duration

    parts = []
    weight = entry["actual_weight_tenths_lb"]
    if weight is not None:
        parts.append(f"{weight // 10}.{weight % 10} lb")
    for number, row in enumerate(entry["sets"], 1):
        if row["status"] == "completed":
            readings = []
            if row["actual_reps"] is not None:
                readings.append(f"{row['actual_reps']} reps")
            if row["actual_duration_seconds"] is not None:
                readings.append(duration(row["actual_duration_seconds"]))
            value = " · ".join(readings) or "Completed"
        else:
            value = "Skipped" if row["status"] == "skipped" else "Not recorded"
        parts.append(f"Set {number}: {value}")
    return "; ".join(parts)


def performance_status(entry):
    """Describe the last session separately from the last performed result."""
    if entry is None:
        return "No previous session"
    completed = sum(row["status"] == "completed" for row in entry["sets"])
    if completed == 0:
        return "Skipped"
    return "Completed" if completed == len(entry["sets"]) else "Partially completed"


def latest_measurement(entry):
    """Compact actual results, retaining unknown and skipped set positions."""
    if entry is None:
        return "No previous performance"
    from .csv_export import duration, weight

    def reading(row, field, formatter):
        if row["status"] == "skipped":
            return "Skipped"
        if row["status"] != "completed" or row[field] is None:
            return "?"
        return formatter(row[field])

    parts = []
    if entry["actual_weight_tenths_lb"] is not None:
        parts.append(weight(entry["actual_weight_tenths_lb"]) + " lbs")
    if entry["capabilities"] & 2:
        parts.append(
            "Reps: "
            + "-".join(reading(row, "actual_reps", str) for row in entry["sets"])
        )
    if entry["capabilities"] & 4:
        parts.append(
            "Time: "
            + " / ".join(
                reading(row, "actual_duration_seconds", duration)
                for row in entry["sets"]
            )
        )
    return " - ".join(parts) or "No previous performance"
