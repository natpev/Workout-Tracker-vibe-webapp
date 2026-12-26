# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Build disposable source presets, respecting the source version's constraints."""

from uuid import uuid4
from workout_tracker import catalog as live
from workout_tracker.archive_measurements import LEGACY, configure, configuration
from workout_tracker.catalog import (
    ValidationError,
    MissingRecord,
    create_routine,
    person,
    routine,
    text,
    entry,
    default_values,
)
from . import fixture_writer


def mask(values):
    """Read bounded capability flags or an existing configuration's explicit mask."""
    if values.get("capabilities_form") == "yes":
        result = sum(
            bit
            for key, bit in (
                ("enable_weight", 1),
                ("enable_reps", 2),
                ("enable_duration", 4),
            )
            if values.get(key) == "yes"
        )
    elif values.get("capabilities") is not None:
        raw = str(values["capabilities"])
        if raw not in tuple(str(i) for i in range(1, 8)):
            raise ValidationError("Choose at least one measurement capability.")
        result = int(raw)
    else:
        result = LEGACY.get(values.get("measurement_type"), 0)
    if result not in range(1, 8):
        raise ValidationError("Choose at least one measurement capability.")
    return result


def adapt(db, values):
    """All schema-13 configuration writes use the same flex representation."""
    if db.execute("PRAGMA user_version").fetchone()[0] < 13:
        return values
    return dict(values, measurement_type="flex", capabilities=mask(values))


def insert_sets(db, entry_id, rows, source="live"):
    """Write one SQL row per set; skipped measurements are actual SQL NULL values."""
    table = "workout_sets" if source == "live" else "historical_sets"
    for index, row in enumerate(rows):
        db.execute(
            f"INSERT INTO {table} VALUES (?,?,?,?,?)",
            (
                entry_id,
                index,
                row["status"],
                row["actual_reps"],
                row["actual_duration_seconds"],
            ),
        )


def basis_configuration(connection, values, kind):
    """Validate structured metadata only on explicit schema 9; old schemas remain readable."""
    from workout_tracker import basis

    if kind == "flex" and not int(values.get("capabilities", 0)) & 1:
        return values.get("_assigned_basis") or "not_configured"
    if (
        connection.execute("PRAGMA user_version").fetchone()[0] >= 10
        and kind != "time"
        and values.get("weight_basis") not in ("total", "per_side")
    ):
        raise ValidationError(
            "Select Total Weight or Per Hand / Side before creating this exercise."
        )
    value = (
        values.get("weight_basis", "not_configured")
        if connection.execute("PRAGMA user_version").fetchone()[0] >= 11
        and kind == "time"
        else basis.parse(values, kind)
    )
    if value != "not_configured" and not basis.enabled(connection):
        raise ValidationError("Weight Basis requires explicit schema-9 migration.")
    return value


def shared_library(connection):
    """Read the actual schema; legacy schemas retain their original ownership rules."""
    return connection.execute("PRAGMA user_version").fetchone()[0] >= 5


def locked_configuration(
    connection, identity, current, values, *, confirmed_type_change=False
):
    """Enforce immutable convention and deliberate type corrections at the service boundary."""
    if connection.execute("PRAGMA user_version").fetchone()[0] >= 11:
        from .measurement_rules import configuration

        return configuration(
            connection, identity, current, values, confirmed_type_change
        )
    if connection.execute("PRAGMA user_version").fetchone()[0] < 10:
        return values
    library = connection.execute(
        "SELECT * FROM exercise_defaults WHERE exercise_id=?", (identity,)
    ).fetchone()
    if library is None:
        raise ValidationError("Exercise Library defaults are missing.")
    kind = values.get("measurement_type")
    if (kind == "time") != (library["measurement_type"] == "time"):
        raise ValidationError(
            "This measurement type would invalidate permanent Weight Basis. Create a new exercise instead."
        )
    if "weight_basis" in values and values["weight_basis"] != library["weight_basis"]:
        raise ValidationError(
            "Weight Basis is locked after exercise creation. Create a new exercise instead."
        )
    return dict(
        values,
        weight_basis=library["weight_basis"],
        weight_meaning=current["weight_meaning"],
    )


def require_configuration_schema(connection, configuration):
    """Refuse the new mode on retained schemas without implicitly migrating them."""
    if (
        configuration[0] == "flex"
        and connection.execute("PRAGMA user_version").fetchone()[0] < 13
    ):
        raise ValidationError(
            "Flexible capabilities require explicit schema-13 migration."
        )
    if (
        configuration[0] == "weight_duration"
        and connection.execute("PRAGMA user_version").fetchone()[0] < 8
    ):
        raise ValidationError("Weight + Duration requires explicit schema-8 migration.")


@fixture_writer(live.definitions)
def definitions(connection, person_id):
    """List selectable IDs globally on schema 5, or locally on retained old schemas."""
    person(connection, person_id)
    clause, args = (
        ("", ()) if shared_library(connection) else (" AND person_id=?", (person_id,))
    )
    return connection.execute(
        "SELECT * FROM exercises WHERE archived=0"
        + clause
        + " ORDER BY name COLLATE NOCASE,id",
        args,
    ).fetchall()


@fixture_writer(live.definition)
def definition(connection, person_id, exercise_id):
    """Read a shared active identity; old schemas still enforce local ownership."""
    person(connection, person_id)
    clause, args = (
        ("", (exercise_id,))
        if shared_library(connection)
        else (" AND person_id=?", (exercise_id, person_id))
    )
    row = connection.execute(
        "SELECT * FROM exercises WHERE id=? AND archived=0" + clause, args
    ).fetchone()
    if row is None:
        raise MissingRecord("Exercise not found for this person.")
    return row


@fixture_writer(live.unique_name)
def unique_name(connection, person_id, name, excluding=None):
    """Prevent new case-insensitive duplicates, without merging old identities.

    Python casefold handles Unicode names; archived definitions also reserve a
    name. Existing migrated duplicates stay separately selectable by permanent ID.
    """
    name = text(name, "Exercise name")
    if shared_library(connection):
        for row in connection.execute("SELECT id,name FROM exercises"):
            if row["id"] != excluding and row["name"].casefold() == name.casefold():
                raise ValidationError(
                    "This exercise name is already registered. Select its existing library entry or choose a distinct name."
                )
    return name


@fixture_writer(live.create_definition)
def create_definition(connection, person_id, name, values=None):
    """Validate a global preset before inserting its identity and defaults together.

    person_id records provenance, not ownership. The caller owns the transaction;
    schema-7 inputs are validated before the first write so a rejected preset
    cannot leave an identity missing its required default row.
    """
    person(connection, person_id)
    values = adapt(
        connection,
        values or dict(measurement_type="weight", target_sets="3", target_reps="12"),
    )
    if connection.execute("PRAGMA user_version").fetchone()[0] >= 10:
        values = dict(values or {}, weight_meaning="")
    configuration = (
        configure(
            values or dict(measurement_type="weight", target_sets="3", target_reps="12")
        )
        if connection.execute("PRAGMA user_version").fetchone()[0] >= 7
        else None
    )
    if configuration is not None:
        require_configuration_schema(connection, configuration)
    selected = (
        basis_configuration(connection, values or {}, configuration[0])
        if configuration is not None
        else "not_configured"
    )
    identity = uuid4().hex
    connection.execute(
        "INSERT INTO exercises(id,person_id,name) VALUES (?,?,?)",
        (identity, person_id, unique_name(connection, person_id, name)),
    )
    if configuration is not None:
        if connection.execute("PRAGMA user_version").fetchone()[0] >= 11:
            from .measurement_rules import ensure

            ensure(
                connection,
                identity,
                "time"
                if configuration[0] == "flex" and not values["capabilities"] & 1
                else configuration[0],
                selected,
            )
        if connection.execute("PRAGMA user_version").fetchone()[0] >= 13:
            connection.execute(
                "INSERT INTO exercise_defaults(exercise_id,measurement_type,target_sets,target_reps,target_duration_seconds,unit,weight_meaning,notes,weight_basis,capabilities) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (identity, *configuration, selected, values["capabilities"]),
            )
        elif connection.execute("PRAGMA user_version").fetchone()[0] >= 9:
            connection.execute(
                "INSERT INTO exercise_defaults(exercise_id,measurement_type,target_sets,target_reps,target_duration_seconds,unit,weight_meaning,notes,weight_basis) VALUES (?,?,?,?,?,?,?,?,?)",
                (identity, *configuration, selected),
            )
        else:
            connection.execute(
                "INSERT INTO exercise_defaults VALUES (?,?,?,?,?,?,?,?)",
                (identity, *configuration),
            )
    return identity


@fixture_writer(live.exercise_defaults)
def exercise_defaults(connection, person_id, identity):
    """Read a shared preset; never derive another person's recorded performance."""
    if connection.execute("PRAGMA user_version").fetchone()[0] < 7:
        raise ValidationError("Library defaults require explicit schema-7 migration.")
    definition(connection, person_id, identity)
    row = connection.execute(
        "SELECT * FROM exercise_defaults WHERE exercise_id=?", (identity,)
    ).fetchone()
    if row is None:
        raise ValidationError("Library defaults require schema 7.")
    return row


@fixture_writer(live.update_definition)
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


@fixture_writer(live.update_defaults)
def update_defaults(
    connection, person_id, identity, values, *, confirmed_type_change=False
):
    """Validate and change only global defaults; existing routines stay independent."""
    current = exercise_defaults(connection, person_id, identity)
    values = adapt(connection, values)
    if "weight_meaning" not in values:
        values = dict(values, weight_meaning=current["weight_meaning"])
    if "weight_basis" in current.keys() and "weight_basis" not in values:
        values = dict(values, weight_basis=current["weight_basis"])
    values = locked_configuration(
        connection,
        identity,
        current,
        values,
        confirmed_type_change=confirmed_type_change,
    )
    configuration = configure(values)
    require_configuration_schema(connection, configuration)
    selected = basis_configuration(connection, values, configuration[0])
    if connection.execute("PRAGMA user_version").fetchone()[0] >= 11:
        from .measurement_rules import ensure

        ensure(
            connection,
            identity,
            "time"
            if configuration[0] == "flex" and not values["capabilities"] & 1
            else configuration[0],
            selected,
        )
    if connection.execute("PRAGMA user_version").fetchone()[0] >= 13:
        connection.execute(
            "UPDATE exercise_defaults SET measurement_type=?,target_sets=?,target_reps=?,target_duration_seconds=?,unit=?,weight_meaning=?,notes=?,weight_basis=?,capabilities=? WHERE exercise_id=?",
            (*configuration, selected, values["capabilities"], identity),
        )
    elif connection.execute("PRAGMA user_version").fetchone()[0] >= 9:
        connection.execute(
            "UPDATE exercise_defaults SET measurement_type=?,target_sets=?,target_reps=?,target_duration_seconds=?,unit=?,weight_meaning=?,notes=?,weight_basis=? WHERE exercise_id=?",
            (*configuration, selected, identity),
        )
    else:
        connection.execute(
            "UPDATE exercise_defaults SET measurement_type=?,target_sets=?,target_reps=?,target_duration_seconds=?,unit=?,weight_meaning=?,notes=? WHERE exercise_id=?",
            (*configuration, identity),
        )


@fixture_writer(live.add_entry)
def add_entry(connection, person_id, routine_id, values):
    """Add a configuration linked to an existing or newly created permanent exercise."""
    routine(connection, person_id, routine_id)
    exercise_id = values.get("exercise_id")
    if exercise_id and values.get("use_library_defaults") == "yes":
        values = default_values(exercise_defaults(connection, person_id, exercise_id))
    values = adapt(connection, values)
    if exercise_id and connection.execute("PRAGMA user_version").fetchone()[0] >= 10:
        current = exercise_defaults(connection, person_id, exercise_id)
        values = locked_configuration(
            connection, exercise_id, current, values, confirmed_type_change=True
        )
    if (
        not exercise_id
        and connection.execute("PRAGMA user_version").fetchone()[0] >= 10
    ):
        values = dict(values, weight_meaning="")
    configuration = configure(values)
    require_configuration_schema(connection, configuration)
    basis_configuration(connection, values, configuration[0])
    if exercise_id:
        definition(connection, person_id, exercise_id)
    else:
        exercise_id = create_definition(
            connection, person_id, values.get("name"), values
        )
    if connection.execute("PRAGMA user_version").fetchone()[0] >= 11:
        from .measurement_rules import ensure

        ensure(
            connection,
            exercise_id,
            "time"
            if configuration[0] == "flex" and not values["capabilities"] & 1
            else configuration[0],
            basis_configuration(connection, values, configuration[0]),
        )
    identity = uuid4().hex
    position = connection.execute(
        "SELECT coalesce(max(position),-1)+1 FROM routine_exercises WHERE routine_id=?",
        (routine_id,),
    ).fetchone()[0]
    columns = "id,person_id,routine_id,exercise_id,position,measurement_type,target_sets,target_reps,target_duration_seconds,unit,weight_meaning,notes"
    stored = (identity, person_id, routine_id, exercise_id, position, *configuration)
    if connection.execute("PRAGMA user_version").fetchone()[0] >= 9:
        columns += ",weight_basis"
        stored += (basis_configuration(connection, values, configuration[0]),)
    if connection.execute("PRAGMA user_version").fetchone()[0] >= 13:
        columns += ",capabilities"
        stored += (values["capabilities"],)
    connection.execute(
        f"INSERT INTO routine_exercises({columns}) VALUES ({','.join('?' for _ in stored)})",
        stored,
    )
    return identity


@fixture_writer(live.update_entry)
def update_entry(
    connection, person_id, routine_id, entry_id, values, *, confirmed_type_change=False
):
    """Edit only routine configuration; permanent exercise identity stays unchanged."""
    current = entry(connection, person_id, routine_id, entry_id)
    values = adapt(connection, values)
    if "weight_meaning" not in values:
        values = dict(values, weight_meaning=current["weight_meaning"])
    if "weight_basis" in current.keys() and "weight_basis" not in values:
        values = dict(values, weight_basis=current["weight_basis"])
    values = locked_configuration(
        connection,
        current["exercise_id"],
        current,
        values,
        confirmed_type_change=confirmed_type_change,
    )
    configuration = configure(values)
    require_configuration_schema(connection, configuration)
    selected = basis_configuration(connection, values, configuration[0])
    if connection.execute("PRAGMA user_version").fetchone()[0] >= 11:
        from .measurement_rules import ensure

        ensure(
            connection,
            current["exercise_id"],
            "time"
            if configuration[0] == "flex" and not values["capabilities"] & 1
            else configuration[0],
            selected,
        )
    if connection.execute("PRAGMA user_version").fetchone()[0] >= 13:
        connection.execute(
            "UPDATE routine_exercises SET measurement_type=?,target_sets=?,target_reps=?,target_duration_seconds=?,unit=?,weight_meaning=?,notes=?,weight_basis=?,capabilities=? WHERE id=? AND person_id=? AND routine_id=?",
            (
                *configuration,
                selected,
                values["capabilities"],
                entry_id,
                person_id,
                routine_id,
            ),
        )
        return
    if connection.execute("PRAGMA user_version").fetchone()[0] >= 9:
        connection.execute(
            "UPDATE routine_exercises SET measurement_type=?,target_sets=?,target_reps=?,target_duration_seconds=?,unit=?,weight_meaning=?,notes=?,weight_basis=? WHERE id=? AND person_id=? AND routine_id=?",
            (*configuration, selected, entry_id, person_id, routine_id),
        )
        return
    connection.execute(
        "UPDATE routine_exercises SET measurement_type=?,target_sets=?,target_reps=?,"
        "target_duration_seconds=?,unit=?,weight_meaning=?,notes=? WHERE id=? AND person_id=? AND routine_id=?",
        (*configuration, entry_id, person_id, routine_id),
    )


@fixture_writer(live.copy_routine)
def copy_routine(connection, source_person, source_id, destination_person, name):
    """Copy settings into fresh routine/items; schema 5 reuses global exercise IDs.

    No results, drafts or recommendations are copied. Older schemas retain their
    local definition copy behavior. Caller commits or rolls back the whole copy.
    """
    routine(connection, source_person, source_id)
    person(connection, destination_person)
    new_routine = create_routine(connection, destination_person, name)
    definitions = {}
    rows = connection.execute(
        "SELECT re.*, e.name FROM routine_exercises re JOIN exercises e ON re.exercise_id=e.id "
        "WHERE re.routine_id=? ORDER BY re.position",
        (source_id,),
    ).fetchall()
    for row in rows:
        if row["exercise_id"] not in definitions:
            definitions[row["exercise_id"]] = (
                row["exercise_id"]
                if shared_library(connection)
                else create_definition(connection, destination_person, row["name"])
            )
        duration = row["target_duration_seconds"] or 0
        copied_entry = add_entry(
            connection,
            destination_person,
            new_routine,
            {
                "exercise_id": definitions[row["exercise_id"]],
                "capabilities": row["capabilities"]
                if "capabilities" in row.keys()
                else None,
                "measurement_type": row["measurement_type"],
                "target_sets": row["target_sets"],
                "target_reps": row["target_reps"],
                "minutes": duration // 60,
                "seconds": duration % 60,
                "weight_meaning": row["weight_meaning"],
                "notes": row["notes"],
                "weight_basis": row["weight_basis"]
                if "weight_basis" in row.keys()
                else "not_configured",
            },
        )
        if connection.execute("PRAGMA user_version").fetchone()[0] >= 10:
            # A deliberate routine copy retains its source's legacy descriptive
            # metadata too; normal new Library additions inherit global defaults.
            connection.execute(
                "UPDATE routine_exercises SET weight_meaning=? WHERE id=?",
                (row["weight_meaning"], copied_entry),
            )
    return new_routine
