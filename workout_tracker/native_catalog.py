# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Validate and store capability-based presets in the caller's transaction.

Preview is read-only. Assign a lifetime convention only with the confirmed
write, including when Weight is first enabled on a routine override.
"""

from uuid import uuid4

from . import catalog as c, measurements

FIELDS = (
    "weight_basis",
    "capabilities",
    "target_sets",
    "target_reps",
    "target_duration_seconds",
    "unit",
    "notes",
)
COLUMNS = ",".join(FIELDS)
PARAMETERS = ",".join(":" + name for name in FIELDS)
ASSIGNMENTS = ",".join(f"{name}=:{name}" for name in FIELDS)


def configuration(db, exercise, current, values, confirmed=False):
    config = measurements.targets(values)
    caps = config["capabilities"]
    if current is not None and caps != current["capabilities"] and not confirmed:
        raise c.ValidationError("Confirm this measurement change before saving.")
    selected = values.get("weight_basis")
    if exercise:
        from .measurement_rules import assigned

        permanent = assigned(db, exercise)
        if permanent:
            if selected not in (None, "", permanent) and (
                caps & measurements.WEIGHT or selected != "not_configured"
            ):
                raise c.ValidationError(
                    "Weight Basis is permanent, even when Weight is disabled."
                )
            selected = permanent
        elif not caps & measurements.WEIGHT:
            selected = "not_configured"
    elif not caps & measurements.WEIGHT:
        selected = "not_configured"
    if caps & measurements.WEIGHT and selected not in ("total", "per_side"):
        raise c.ValidationError("Choose the permanent Weight Basis for this exercise.")
    return dict(config, weight_basis=selected)


def create(db, person, name, values):
    config = configuration(db, None, None, values)
    identity = uuid4().hex
    db.execute(
        "INSERT INTO exercises(id,person_id,name) VALUES (?,?,?)",
        (identity, person, c.unique_name(db, person, name)),
    )
    db.execute(
        f"INSERT INTO exercise_defaults(exercise_id,{COLUMNS}) VALUES (:exercise,{PARAMETERS})",
        dict(config, exercise=identity),
    )
    return identity


def assign(db, exercise, config):
    if config["capabilities"] & measurements.WEIGHT:
        db.execute(
            """UPDATE exercise_defaults SET weight_basis=?
            WHERE exercise_id=? AND weight_basis='not_configured'""",
            (config["weight_basis"], exercise),
        )


def update(db, current, values, confirmed):
    exercise = current["exercise_id"]
    config = configuration(db, exercise, current, values, confirmed)
    if "routine_id" in current.keys():
        assign(db, exercise, config)
        db.execute(
            f"""UPDATE routine_exercises SET {ASSIGNMENTS}
            WHERE id=:id AND person_id=:person_id AND routine_id=:routine_id""",
            dict(current, **config),
        )
    else:
        db.execute(
            f"UPDATE exercise_defaults SET {ASSIGNMENTS} WHERE exercise_id=:exercise",
            dict(config, exercise=exercise),
        )


def add(db, person, routine, values):
    exercise = values.get("exercise_id")
    if exercise:
        defaults = c.exercise_defaults(db, person, exercise)
        if values.get("use_library_defaults") == "yes":
            values = c.default_values(defaults)
        config = configuration(db, exercise, defaults, values, True)
        assign(db, exercise, config)
    else:
        exercise = create(db, person, values.get("name"), values)
        config = dict(c.exercise_defaults(db, person, exercise))
    identity = uuid4().hex
    db.execute(
        f"""INSERT INTO routine_exercises(id,person_id,routine_id,exercise_id,position,{COLUMNS})
        SELECT :id,:person,:routine,:exercise,coalesce(max(position),-1)+1,{PARAMETERS}
        FROM routine_exercises WHERE routine_id=:routine""",
        dict(config, id=identity, person=person, routine=routine, exercise=exercise),
    )
    return identity


def copy(db, source, person, routine):
    """Copy exactly the stored settings, including overrides, never results."""
    for row in db.execute(
        """SELECT r.*,d.weight_basis AS permanent FROM routine_exercises r
            JOIN exercise_defaults d ON d.exercise_id=r.exercise_id
            WHERE r.routine_id=? ORDER BY r.position""",
        (source,),
    ).fetchall():
        db.execute(
            f"""INSERT INTO routine_exercises(id,person_id,routine_id,exercise_id,position,{COLUMNS})
            VALUES (:id,:person_id,:routine_id,:exercise_id,:position,{PARAMETERS})""",
            dict(
                row,
                id=uuid4().hex,
                person_id=person,
                routine_id=routine,
                weight_basis=row["permanent"],
            ),
        )
    return routine
