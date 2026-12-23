# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""People/exercise/routine rules called by web routes with a locked transaction.

Browser forms -> routes -> these functions -> parameterized SQLite reads/writes.
No function opens a database, commits independently, or handles workout results.
Permanent IDs use UUIDs; archives preserve identity for future snapshot history.
"""

import re
from uuid import uuid4


def basis_configuration(connection, values, kind):
    """Validate structured metadata only on explicit schema 9; old schemas remain readable."""
    from . import basis
    if kind=='flex' and not int(values.get('capabilities',0))&1:
        return values.get('_assigned_basis') or 'not_configured'
    if connection.execute('PRAGMA user_version').fetchone()[0]>=10 and kind!='time' and values.get('weight_basis') not in ('total','per_side'):
        raise ValidationError('Select Total Weight or Per Hand / Side before creating this exercise.')
    value=(values.get("weight_basis","not_configured") if connection.execute("PRAGMA user_version").fetchone()[0]>=11 and kind=="time" else basis.parse(values,kind))
    if value!='not_configured' and not basis.enabled(connection):
        raise ValidationError('Weight Basis requires explicit schema-9 migration.')
    return value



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
        "SELECT * FROM routines WHERE id=? AND person_id=? AND archived=0", (routine_id, person_id)
    ).fetchone()
    if row is None:
        raise MissingRecord("Routine not found for this person.")
    return row


def shared_library(connection):
    """Read the actual schema; legacy schemas retain their original ownership rules."""
    return connection.execute("PRAGMA user_version").fetchone()[0] >= 5


def definitions(connection, person_id):
    """List selectable IDs globally on schema 5, or locally on retained old schemas."""
    person(connection, person_id)
    clause, args = ("", ()) if shared_library(connection) else (" AND person_id=?", (person_id,))
    return connection.execute("SELECT * FROM exercises WHERE archived=0" + clause + " ORDER BY name COLLATE NOCASE,id", args).fetchall()


def unique_name(connection, person_id, name, excluding=None):
    """Prevent new case-insensitive duplicates, without merging old identities.

    Python casefold handles Unicode names; archived definitions also reserve a
    name. Existing migrated duplicates stay separately selectable by permanent ID.
    """
    name = text(name, "Exercise name")
    if shared_library(connection):
        for row in connection.execute("SELECT id,name FROM exercises"):
            if row['id'] != excluding and row['name'].casefold() == name.casefold():
                raise ValidationError("This exercise name is already registered. Select its existing library entry or choose a distinct name.")
    return name


def definition(connection, person_id, exercise_id):
    """Read a shared active identity; old schemas still enforce local ownership."""
    person(connection, person_id)
    clause, args = ("", (exercise_id,)) if shared_library(connection) else (" AND person_id=?", (exercise_id, person_id))
    row = connection.execute("SELECT * FROM exercises WHERE id=? AND archived=0" + clause, args).fetchone()
    if row is None:
        raise MissingRecord("Exercise not found for this person.")
    return row


def create_person(connection, name):
    """Insert a new person with a permanent ID; return it for navigation."""
    identity = uuid4().hex
    connection.execute("INSERT INTO people(id,name) VALUES (?,?)", (identity, text(name, "Name")))
    return identity


def update_person(connection, identity, name, action):
    """Rename/archive/reactivate without deleting any person's records."""
    person(connection, identity, archived=True)
    if action == "rename":
        connection.execute("UPDATE people SET name=? WHERE id=?", (text(name, "Name"), identity))
    elif action in ("archive", "reactivate"):
        connection.execute("UPDATE people SET archived=? WHERE id=?", (int(action == "archive"), identity))
    else:
        raise ValidationError("Unknown person action.")


def create_definition(connection, person_id, name, values=None):
    """Validate a global preset before inserting its identity and defaults together.

    person_id records provenance, not ownership. The caller owns the transaction;
    schema-7 inputs are validated before the first write so a rejected preset
    cannot leave an identity missing its required default row.
    """
    person(connection, person_id)
    if connection.execute("PRAGMA user_version").fetchone()[0] == 16:
        from . import native_catalog
        return native_catalog.create(connection, person_id, name, values or {})
    from .measurements import adapt
    values=adapt(connection,values or dict(measurement_type='weight',target_sets='3',target_reps='12'))
    if connection.execute('PRAGMA user_version').fetchone()[0]>=10:
        values=dict(values or {},weight_meaning='')
    configuration=(configure(values or dict(measurement_type='weight',target_sets='3',target_reps='12'))
                   if connection.execute('PRAGMA user_version').fetchone()[0]>=7 else None)
    if configuration is not None:require_configuration_schema(connection,configuration)
    selected=basis_configuration(connection,values or {},configuration[0]) if configuration is not None else 'not_configured'
    identity = uuid4().hex
    connection.execute("INSERT INTO exercises(id,person_id,name) VALUES (?,?,?)",
                       (identity, person_id, unique_name(connection, person_id, name)))
    if configuration is not None:
        if connection.execute('PRAGMA user_version').fetchone()[0]>=11:
            from .measurement_rules import ensure
            ensure(connection,identity,'time' if configuration[0]=='flex' and not values['capabilities']&1 else configuration[0],selected)
        if connection.execute('PRAGMA user_version').fetchone()[0]>=13:
            connection.execute('INSERT INTO exercise_defaults(exercise_id,measurement_type,target_sets,target_reps,target_duration_seconds,unit,weight_meaning,notes,weight_basis,capabilities) VALUES (?,?,?,?,?,?,?,?,?,?)',(identity,*configuration,selected,values['capabilities']))
        elif connection.execute('PRAGMA user_version').fetchone()[0]>=9:
            connection.execute('INSERT INTO exercise_defaults(exercise_id,measurement_type,target_sets,target_reps,target_duration_seconds,unit,weight_meaning,notes,weight_basis) VALUES (?,?,?,?,?,?,?,?,?)',(identity,*configuration,selected))
        else:connection.execute('INSERT INTO exercise_defaults VALUES (?,?,?,?,?,?,?,?)',(identity,*configuration))
    return identity


def exercise_defaults(connection,person_id,identity):
    """Read a shared preset; never derive another person's recorded performance."""
    if connection.execute('PRAGMA user_version').fetchone()[0]<7:
        raise ValidationError('Library defaults require explicit schema-7 migration.')
    definition(connection,person_id,identity)
    row=connection.execute('SELECT * FROM exercise_defaults WHERE exercise_id=?',(identity,)).fetchone()
    if row is None:raise ValidationError('Library defaults require schema 7.')
    return row


def locked_configuration(connection, identity, current, values, *, confirmed_type_change=False):
    """Enforce immutable convention and deliberate type corrections at the service boundary."""
    if connection.execute('PRAGMA user_version').fetchone()[0]>=11:
        from .measurement_rules import configuration
        return configuration(connection,identity,current,values,confirmed_type_change)
    if connection.execute('PRAGMA user_version').fetchone()[0] < 10:
        return values
    library=connection.execute('SELECT * FROM exercise_defaults WHERE exercise_id=?',(identity,)).fetchone()
    if library is None:
        raise ValidationError('Exercise Library defaults are missing.')
    kind=values.get('measurement_type')
    if (kind=='time') != (library['measurement_type']=='time'):
        raise ValidationError('This measurement type would invalidate permanent Weight Basis. Create a new exercise instead.')
    if 'weight_basis' in values and values['weight_basis']!=library['weight_basis']:
        raise ValidationError('Weight Basis is locked after exercise creation. Create a new exercise instead.')
    return dict(values, weight_basis=library['weight_basis'], weight_meaning=current['weight_meaning'])


def update_defaults(connection,person_id,identity,values,*,confirmed_type_change=False):
    """Validate and change only global defaults; existing routines stay independent."""
    current=exercise_defaults(connection,person_id,identity)
    if connection.execute("PRAGMA user_version").fetchone()[0] == 16:
        from . import native_catalog
        return native_catalog.update(connection, current, values, confirmed_type_change)
    from .measurements import adapt
    values=adapt(connection,values)
    if "weight_meaning" not in values:values=dict(values,weight_meaning=current["weight_meaning"])
    if 'weight_basis' in current.keys() and 'weight_basis' not in values:
        values=dict(values,weight_basis=current['weight_basis'])
    values=locked_configuration(connection,identity,current,values,confirmed_type_change=confirmed_type_change)
    configuration=configure(values)
    require_configuration_schema(connection,configuration)
    selected=basis_configuration(connection,values,configuration[0])
    if connection.execute('PRAGMA user_version').fetchone()[0]>=11:
        from .measurement_rules import ensure
        ensure(connection,identity,'time' if configuration[0]=='flex' and not values['capabilities']&1 else configuration[0],selected)
    if connection.execute('PRAGMA user_version').fetchone()[0]>=13:
        connection.execute('UPDATE exercise_defaults SET measurement_type=?,target_sets=?,target_reps=?,target_duration_seconds=?,unit=?,weight_meaning=?,notes=?,weight_basis=?,capabilities=? WHERE exercise_id=?',(*configuration,selected,values['capabilities'],identity))
    elif connection.execute('PRAGMA user_version').fetchone()[0]>=9:
        connection.execute('UPDATE exercise_defaults SET measurement_type=?,target_sets=?,target_reps=?,target_duration_seconds=?,unit=?,weight_meaning=?,notes=?,weight_basis=? WHERE exercise_id=?',(*configuration,selected,identity))
    else:connection.execute('UPDATE exercise_defaults SET measurement_type=?,target_sets=?,target_reps=?,target_duration_seconds=?,unit=?,weight_meaning=?,notes=? WHERE exercise_id=?',(*configuration,identity))


def default_values(row):
    """Convert a stored preset into the same validated inputs routine editing uses."""
    result=dict(row);duration=row['target_duration_seconds']
    if duration is not None:result.update(minutes=duration//60,seconds=duration%60)
    return result


def update_definition(connection, person_id, identity, name, action):
    """Rename everywhere this identity is reused; archive without cascading deletes."""
    definition(connection, person_id, identity)
    if action == "rename":
        connection.execute("UPDATE exercises SET name=? WHERE id=?",
                           (unique_name(connection, person_id, name, identity), identity))
    elif action == "archive":
        used = connection.execute(
            "SELECT 1 FROM routine_exercises re JOIN routines r ON r.id=re.routine_id "
            "WHERE re.exercise_id=? AND r.archived=0 LIMIT 1", (identity,)).fetchone()
        if used:
            raise ValidationError("Remove this exercise from active routines before archiving it.")
        connection.execute("UPDATE exercises SET archived=1 WHERE id=?", (identity,))
    else:
        raise ValidationError("Unknown exercise action.")


def create_routine(connection, person_id, name):
    """Insert an empty routine at the end, preserving all existing routine IDs."""
    person(connection, person_id)
    identity = uuid4().hex
    position = connection.execute("SELECT coalesce(max(position),-1)+1 FROM routines WHERE person_id=?",
                                  (person_id,)).fetchone()[0]
    connection.execute("INSERT INTO routines(id,person_id,name,position) VALUES (?,?,?,?)",
                       (identity, person_id, text(name, "Routine name"), position))
    return identity


def configure(values):
    """Convert browser targets to one valid typed configuration, never measurements.

    Only fields for the selected mode are retained. Minute/second inputs become
    a single integer second target, never multiplied by sets. A target must be
    positive; limits bound mistakes without choosing future actual-result rules.
    """
    if values.get("measurement_type")=="flex":
        from .measurements import configuration
        return configuration(values)
    kind = values.get("measurement_type", "")
    sets = integer(values.get("target_sets", ""), "Sets", 1, 1000)
    notes = str(values.get("notes", "")).strip()
    if len(notes) > 2000:
        raise ValidationError("Notes must contain at most 2000 characters.")
    if kind not in ('weight','time','weight_duration'):
        raise ValidationError('Choose Weight, Time or Weight + Duration.')
    has_weight = kind in ('weight','weight_duration')
    meaning = str(values.get('weight_meaning','')).strip() if has_weight else ''
    if has_weight and values.get('unit','lb') != 'lb':
        raise ValidationError('Weight unit must be pounds (lb).')
    if len(meaning) > 200:
        raise ValidationError('Weight meaning must contain at most 200 characters.')
    if kind == 'weight':
        reps = integer(values.get('target_reps',''), 'Target reps', 1, 10000)
        return kind, sets, reps, None, 'lb', meaning, notes
    from .durations import parse_duration
    try:duration=parse_duration(values.get('minutes',''),values.get('seconds',''),359999)
    except ValueError as error:raise ValidationError(str(error)) from error
    if duration is None:raise ValidationError('Specify a positive target duration.')
    return kind, sets, None, duration, 'lb' if has_weight else None, meaning, notes


def require_configuration_schema(connection, configuration):
    """Refuse the new mode on retained schemas without implicitly migrating them."""
    if configuration[0]=='flex' and connection.execute('PRAGMA user_version').fetchone()[0]<13:
        raise ValidationError('Flexible capabilities require explicit schema-13 migration.')
    if configuration[0] == 'weight_duration' and connection.execute('PRAGMA user_version').fetchone()[0] < 8:
        raise ValidationError('Weight + Duration requires explicit schema-8 migration.')


def add_entry(connection, person_id, routine_id, values):
    """Add a configuration linked to an existing or newly created permanent exercise."""
    routine(connection, person_id, routine_id)
    if connection.execute("PRAGMA user_version").fetchone()[0] == 16:
        from . import native_catalog
        return native_catalog.add(connection, person_id, routine_id, values)
    from .measurements import adapt
    exercise_id = values.get("exercise_id")
    if exercise_id and values.get("use_library_defaults")=="yes":
        values=default_values(exercise_defaults(connection,person_id,exercise_id))
    values=adapt(connection,values)
    if exercise_id and connection.execute('PRAGMA user_version').fetchone()[0]>=10:
        current=exercise_defaults(connection,person_id,exercise_id)
        values=locked_configuration(connection,exercise_id,current,values,confirmed_type_change=True)
    if not exercise_id and connection.execute('PRAGMA user_version').fetchone()[0]>=10:
        values=dict(values,weight_meaning='')
    configuration = configure(values)
    require_configuration_schema(connection,configuration)
    basis_configuration(connection,values,configuration[0])
    if exercise_id:
        definition(connection, person_id, exercise_id)
    else:
        exercise_id = create_definition(connection, person_id, values.get("name"), values)
    if connection.execute('PRAGMA user_version').fetchone()[0]>=11:
        from .measurement_rules import ensure
        ensure(connection,exercise_id,'time' if configuration[0]=='flex' and not values['capabilities']&1 else configuration[0],basis_configuration(connection,values,configuration[0]))
    identity = uuid4().hex
    position = connection.execute(
        "SELECT coalesce(max(position),-1)+1 FROM routine_exercises WHERE routine_id=?", (routine_id,)
    ).fetchone()[0]
    columns="id,person_id,routine_id,exercise_id,position,measurement_type,target_sets,target_reps,target_duration_seconds,unit,weight_meaning,notes"
    stored=(identity,person_id,routine_id,exercise_id,position,*configuration)
    if connection.execute('PRAGMA user_version').fetchone()[0]>=9:
        columns+=",weight_basis"
        stored+=(basis_configuration(connection,values,configuration[0]),)
    if connection.execute('PRAGMA user_version').fetchone()[0]>=13:
        columns+=',capabilities';stored+=(values['capabilities'],)
    connection.execute(f"INSERT INTO routine_exercises({columns}) VALUES ({','.join('?' for _ in stored)})",stored)
    return identity


def entry(connection, person_id, routine_id, entry_id):
    """Load a routine item through both person/routine ownership constraints."""
    routine(connection, person_id, routine_id)
    row = connection.execute(
        "SELECT re.*, e.name FROM routine_exercises re JOIN exercises e ON e.id=re.exercise_id "
        "WHERE re.id=? AND re.routine_id=? AND re.person_id=?", (entry_id, routine_id, person_id)
    ).fetchone()
    if row is None:
        raise MissingRecord("Routine exercise not found for this person.")
    return row


def update_entry(connection, person_id, routine_id, entry_id, values,*,confirmed_type_change=False):
    """Edit only routine configuration; permanent exercise identity stays unchanged."""
    current=entry(connection, person_id, routine_id, entry_id)
    if connection.execute("PRAGMA user_version").fetchone()[0] == 16:
        from . import native_catalog
        return native_catalog.update(connection, current, values, confirmed_type_change)
    from .measurements import adapt
    values=adapt(connection,values)
    if "weight_meaning" not in values:values=dict(values,weight_meaning=current["weight_meaning"])
    if 'weight_basis' in current.keys() and 'weight_basis' not in values:
        values=dict(values,weight_basis=current['weight_basis'])
    values=locked_configuration(connection,current['exercise_id'],current,values,confirmed_type_change=confirmed_type_change)
    configuration = configure(values)
    require_configuration_schema(connection,configuration)
    selected=basis_configuration(connection,values,configuration[0])
    if connection.execute('PRAGMA user_version').fetchone()[0]>=11:
        from .measurement_rules import ensure
        ensure(connection,current['exercise_id'],'time' if configuration[0]=='flex' and not values['capabilities']&1 else configuration[0],selected)
    if connection.execute('PRAGMA user_version').fetchone()[0]>=13:
        connection.execute('UPDATE routine_exercises SET measurement_type=?,target_sets=?,target_reps=?,target_duration_seconds=?,unit=?,weight_meaning=?,notes=?,weight_basis=?,capabilities=? WHERE id=? AND person_id=? AND routine_id=?',(*configuration,selected,values['capabilities'],entry_id,person_id,routine_id))
        return
    if connection.execute('PRAGMA user_version').fetchone()[0]>=9:
        connection.execute("UPDATE routine_exercises SET measurement_type=?,target_sets=?,target_reps=?,target_duration_seconds=?,unit=?,weight_meaning=?,notes=?,weight_basis=? WHERE id=? AND person_id=? AND routine_id=?",(*configuration,selected,entry_id,person_id,routine_id))
        return
    connection.execute(
        "UPDATE routine_exercises SET measurement_type=?,target_sets=?,target_reps=?,"
        "target_duration_seconds=?,unit=?,weight_meaning=?,notes=? WHERE id=? AND person_id=? AND routine_id=?",
        (*configuration, entry_id, person_id, routine_id),
    )


def move(connection, table, owner_column, owner_id, identity, direction):
    """Move one routine/item with two-pass positions to respect UNIQUE constraints.

    SQL identifiers are chosen only by our caller, never browser input. Archived
    routines are left in the sequence but are not candidates for UI movement.
    """
    if (table, owner_column) not in (("routines", "person_id"), ("routine_exercises", "routine_id")):
        raise ValueError("Unsupported ordering table")
    if direction not in ("up", "down"):
        raise ValidationError("Choose up or down.")
    active_filter = " AND archived=0" if table == "routines" else ""
    rows = connection.execute(f"SELECT id,position FROM {table} WHERE {owner_column}=?{active_filter} ORDER BY position",
                              (owner_id,)).fetchall()
    identities = [row["id"] for row in rows]
    if identity not in identities:
        raise MissingRecord("Ordered item not found.")
    index = identities.index(identity)
    destination = index + (-1 if direction == "up" else 1)
    if not 0 <= destination < len(identities):
        return
    identities[index], identities[destination] = identities[destination], identities[index]
    positions = [row["position"] for row in rows]
    maximum = connection.execute(f"SELECT coalesce(max(position),0) FROM {table} WHERE {owner_column}=?",
                                 (owner_id,)).fetchone()[0]
    offset = maximum + len(rows) + 1
    for index, current in enumerate(identities):
        connection.execute(f"UPDATE {table} SET position=? WHERE id=?", (offset + index, current))
    for index, current in enumerate(identities):
        connection.execute(f"UPDATE {table} SET position=? WHERE id=?", (positions[index], current))


def copy_routine(connection, source_person, source_id, destination_person, name):
    """Copy settings into fresh routine/items; schema 5 reuses global exercise IDs.

    No results, drafts or recommendations are copied. Older schemas retain their
    local definition copy behavior. Caller commits or rolls back the whole copy.
    """
    routine(connection, source_person, source_id)
    person(connection, destination_person)
    new_routine = create_routine(connection, destination_person, name)
    if connection.execute("PRAGMA user_version").fetchone()[0] == 16:
        from . import native_catalog
        return native_catalog.copy(connection, source_id, destination_person, new_routine)
    definitions = {}
    rows = connection.execute(
        "SELECT re.*, e.name FROM routine_exercises re JOIN exercises e ON re.exercise_id=e.id "
        "WHERE re.routine_id=? ORDER BY re.position", (source_id,)).fetchall()
    for row in rows:
        if row["exercise_id"] not in definitions:
            definitions[row["exercise_id"]] = (row["exercise_id"] if shared_library(connection)
                else create_definition(connection, destination_person, row["name"]))
        duration = row["target_duration_seconds"] or 0
        copied_entry=add_entry(connection, destination_person, new_routine, {
            "exercise_id": definitions[row["exercise_id"]], "capabilities": row["capabilities"] if "capabilities" in row.keys() else None,
            "measurement_type": row["measurement_type"],
            "target_sets": row["target_sets"], "target_reps": row["target_reps"],
            "minutes": duration // 60, "seconds": duration % 60,
            "weight_meaning": row["weight_meaning"], "notes": row["notes"],
            "weight_basis": row["weight_basis"] if "weight_basis" in row.keys() else "not_configured",
        })
        if connection.execute('PRAGMA user_version').fetchone()[0]>=10:
            # A deliberate routine copy retains its source's legacy descriptive
            # metadata too; normal new Library additions inherit global defaults.
            connection.execute('UPDATE routine_exercises SET weight_meaning=? WHERE id=?',(row['weight_meaning'],copied_entry))
    return new_routine


def exercise_labels(rows):
    """Return human-readable labels without changing IDs or matching definitions.

    Repeated names get stable option numbers within this displayed list. This
    only distinguishes choices; no identities or histories are merged/repaired.
    """
    from collections import Counter
    rows=list(rows);counts=Counter(row['name'].casefold() for row in rows);seen=Counter();result={}
    for row in sorted(rows,key=lambda row:(row['name'].casefold(),row['id'])):
        key=row['name'].casefold();seen[key]+=1
        result[row['id']]=row['name']+(f" (option {seen[key]})" if counts[key]>1 else '')
    return result
