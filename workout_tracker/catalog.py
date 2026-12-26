# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""People/exercise/routine rules called by web routes with a locked transaction.

Browser forms -> routes -> these functions -> parameterized SQLite reads/writes.
No function opens a database, commits independently, or handles workout results.
Permanent IDs use UUIDs; archives preserve identity for future snapshot history.
"""

import re
from uuid import uuid4


class ValidationError(ValueError):
    """A user-correctable form error; transactions are rolled back by the caller."""


class MissingRecord(LookupError):
    """The record is missing, archived or does not belong to the selected person."""


def text(value, label, maximum=100):
    """Validate required trimmed text without interpreting markup or SQL."""
    result = str(value or "").strip()
    if not 1 <= len(result) <= maximum:
        raise ValidationError(f"{label} must contain 1–{maximum} characters.")
    return result


def integer(value, label, minimum, maximum):
    """Accept only base-10 whole numbers within documented form limits."""
    value = str(value)
    if not re.fullmatch(r"[0-9]+", value) or len(value) > 9:
        raise ValidationError(f"{label} must be a whole number.")
    number = int(value)
    if not minimum <= number <= maximum:
        raise ValidationError(f"{label} must be between {minimum} and {maximum}.")
    return number


def person(connection, person_id, *, archived=False):
    """Read the chosen household person; selection is not authentication."""
    row = connection.execute("SELECT * FROM people WHERE id=?", (person_id,)).fetchone()
    if row is None or (row["archived"] and not archived):
        raise MissingRecord("Person not found or archived.")
    return row


def routine(connection, person_id, routine_id):
    """Ownership is checked on every routine operation, not just in the UI."""
    person(connection, person_id)
    row = connection.execute(
        "SELECT * FROM routines WHERE id=? AND person_id=? AND archived=0",
        (routine_id, person_id),
    ).fetchone()
    if row is None:
        raise MissingRecord("Routine not found for this person.")
    return row


def definitions(connection, person_id):
    """Select shared Library identities in stable display order."""
    person(connection, person_id)
    return connection.execute(
        "SELECT * FROM exercises WHERE archived=0 ORDER BY name COLLATE NOCASE,id"
    ).fetchall()


def unique_name(connection, person_id, name, excluding=None):
    """Prevent new case-insensitive duplicates, without merging old identities.

    Python casefold handles Unicode names; archived definitions also reserve a
    name. Existing migrated duplicates stay separately selectable by permanent ID.
    """
    name = text(name, "Exercise name")
    for row in connection.execute("SELECT id,name FROM exercises"):
        if row["id"] != excluding and row["name"].casefold() == name.casefold():
            raise ValidationError(
                "This exercise name is already registered. Select its existing library entry or choose a distinct name."
            )
    return name


def definition(connection, person_id, exercise_id):
    """Only active people may select an active shared identity."""
    person(connection, person_id)
    row = connection.execute(
        "SELECT * FROM exercises WHERE id=? AND archived=0", (exercise_id,)
    ).fetchone()
    if row is None:
        raise MissingRecord("Exercise not found for this person.")
    return row


def create_person(connection, name):
    """Insert a new person with a permanent ID; return it for navigation."""
    identity = uuid4().hex
    connection.execute(
        "INSERT INTO people(id,name) VALUES (?,?)", (identity, text(name, "Name"))
    )
    return identity


def update_person(connection, identity, name, action):
    """Rename/archive/reactivate without deleting any person's records."""
    person(connection, identity, archived=True)
    if action == "rename":
        connection.execute(
            "UPDATE people SET name=? WHERE id=?", (text(name, "Name"), identity)
        )
    elif action in ("archive", "reactivate"):
        connection.execute(
            "UPDATE people SET archived=? WHERE id=?",
            (int(action == "archive"), identity),
        )
    else:
        raise ValidationError("Unknown person action.")


def create_definition(connection, person_id, name, values=None):
    """Validate a global preset before inserting its identity and defaults together.

    person_id records provenance, not ownership. The caller owns the transaction;
    inputs are validated before the first write so a rejected preset
    cannot leave an identity missing its required default row.
    """
    person(connection, person_id)
    from . import native_catalog

    return native_catalog.create(connection, person_id, name, values or {})


def exercise_defaults(connection, person_id, identity):
    """Read a shared preset; never derive another person's recorded performance."""
    definition(connection, person_id, identity)
    row = connection.execute(
        "SELECT * FROM exercise_defaults WHERE exercise_id=?", (identity,)
    ).fetchone()
    if row is None:
        raise ValidationError("Exercise Library defaults are missing.")
    return row


def update_defaults(
    connection, person_id, identity, values, *, confirmed_type_change=False
):
    """Validate and change only global defaults; existing routines stay independent."""
    current = exercise_defaults(connection, person_id, identity)
    from . import native_catalog

    return native_catalog.update(connection, current, values, confirmed_type_change)


def default_values(row):
    """Convert a stored preset into the same validated inputs routine editing uses."""
    result = dict(row)
    duration = row["target_duration_seconds"]
    if duration is not None:
        result.update(minutes=duration // 60, seconds=duration % 60)
    return result


def update_definition(connection, person_id, identity, name, action):
    """Rename everywhere this identity is reused; archive without cascading deletes."""
    definition(connection, person_id, identity)
    if action == "rename":
        connection.execute(
            "UPDATE exercises SET name=? WHERE id=?",
            (unique_name(connection, person_id, name, identity), identity),
        )
    elif action == "archive":
        used = connection.execute(
            "SELECT 1 FROM routine_exercises re JOIN routines r ON r.id=re.routine_id "
            "WHERE re.exercise_id=? AND r.archived=0 LIMIT 1",
            (identity,),
        ).fetchone()
        if used:
            raise ValidationError(
                "Remove this exercise from active routines before archiving it."
            )
        connection.execute("UPDATE exercises SET archived=1 WHERE id=?", (identity,))
    else:
        raise ValidationError("Unknown exercise action.")


def create_routine(connection, person_id, name):
    """Insert an empty routine at the end, preserving all existing routine IDs."""
    person(connection, person_id)
    identity = uuid4().hex
    position = connection.execute(
        "SELECT coalesce(max(position),-1)+1 FROM routines WHERE person_id=?",
        (person_id,),
    ).fetchone()[0]
    connection.execute(
        "INSERT INTO routines(id,person_id,name,position) VALUES (?,?,?,?)",
        (identity, person_id, text(name, "Routine name"), position),
    )
    return identity


def add_entry(connection, person_id, routine_id, values):
    """Add a configuration linked to an existing or newly created permanent exercise."""
    routine(connection, person_id, routine_id)
    from . import native_catalog

    return native_catalog.add(connection, person_id, routine_id, values)


def entry(connection, person_id, routine_id, entry_id):
    """Load a routine item through both person/routine ownership constraints."""
    routine(connection, person_id, routine_id)
    row = connection.execute(
        "SELECT re.*, e.name FROM routine_exercises re JOIN exercises e ON e.id=re.exercise_id "
        "WHERE re.id=? AND re.routine_id=? AND re.person_id=?",
        (entry_id, routine_id, person_id),
    ).fetchone()
    if row is None:
        raise MissingRecord("Routine exercise not found for this person.")
    return row


def update_entry(
    connection, person_id, routine_id, entry_id, values, *, confirmed_type_change=False
):
    """Edit only routine configuration; permanent exercise identity stays unchanged."""
    current = entry(connection, person_id, routine_id, entry_id)
    from . import native_catalog

    return native_catalog.update(connection, current, values, confirmed_type_change)


def move(connection, table, owner_column, owner_id, identity, direction):
    """Move one routine/item with two-pass positions to respect UNIQUE constraints.

    SQL identifiers are chosen only by our caller, never browser input. Archived
    routines are left in the sequence but are not candidates for UI movement.
    """
    if (table, owner_column) not in (
        ("routines", "person_id"),
        ("routine_exercises", "routine_id"),
    ):
        raise ValueError("Unsupported ordering table")
    if direction not in ("up", "down"):
        raise ValidationError("Choose up or down.")
    active_filter = " AND archived=0" if table == "routines" else ""
    rows = connection.execute(
        f"SELECT id,position FROM {table} WHERE {owner_column}=?{active_filter} ORDER BY position",
        (owner_id,),
    ).fetchall()
    identities = [row["id"] for row in rows]
    if identity not in identities:
        raise MissingRecord("Ordered item not found.")
    index = identities.index(identity)
    destination = index + (-1 if direction == "up" else 1)
    if not 0 <= destination < len(identities):
        return
    identities[index], identities[destination] = (
        identities[destination],
        identities[index],
    )
    positions = [row["position"] for row in rows]
    maximum = connection.execute(
        f"SELECT coalesce(max(position),0) FROM {table} WHERE {owner_column}=?",
        (owner_id,),
    ).fetchone()[0]
    offset = maximum + len(rows) + 1
    for index, current in enumerate(identities):
        connection.execute(
            f"UPDATE {table} SET position=? WHERE id=?", (offset + index, current)
        )
    for index, current in enumerate(identities):
        connection.execute(
            f"UPDATE {table} SET position=? WHERE id=?", (positions[index], current)
        )


def copy_routine(connection, source_person, source_id, destination_person, name):
    """Copy settings with fresh routine and item IDs while sharing Library IDs."""
    routine(connection, source_person, source_id)
    person(connection, destination_person)
    new_routine = create_routine(connection, destination_person, name)
    from . import native_catalog

    return native_catalog.copy(connection, source_id, destination_person, new_routine)


def exercise_labels(rows):
    """Return human-readable labels without changing IDs or matching definitions.

    Repeated names get stable option numbers within this displayed list. This
    only distinguishes choices; no identities or histories are merged/repaired.
    """
    from collections import Counter

    rows = list(rows)
    counts = Counter(row["name"].casefold() for row in rows)
    seen = Counter()
    result = {}
    for row in sorted(rows, key=lambda row: (row["name"].casefold(), row["id"])):
        key = row["name"].casefold()
        seen[key] += 1
        result[row["id"]] = row["name"] + (
            f" (option {seen[key]})" if counts[key] > 1 else ""
        )
    return result
