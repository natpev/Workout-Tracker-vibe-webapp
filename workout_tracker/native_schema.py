# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Schema 16 declarations shared by explicit migration and exact storage checks.

Only current values live in session, entry and set rows. Corrections retain
immutable native before/after images. Migration evidence never supplies results.
"""

from .normalized_schema import NORMALIZED_OBJECTS as PREVIOUS

# Reuse only unaffected objects. A retired trigger must never sneak into the
# current schema merely because it references one of the surviving tables.
OBJECTS = {
    name: sql
    for name, sql in PREVIOUS.items()
    if name
    in {
        "people",
        "exercises",
        "routines",
        "exercise_icons",
        "workout_sets",
        "one_active_workout",
        "live_routine_owner_guard",
        "session_completion_validated",
        "entry_delete_protected",
        "session_delete_protected",
        "workout_sets_identity_immutable",
        "correction_revision_guard",
        "workout_corrections_update_protected",
        "workout_corrections_delete_protected",
        "basis_transitions",
        "basis_entry_lookup",
        "basis_transitions_closed",
        "basis_assignments_closed",
        "basis_transition_order",
        "basis_transitions_update_protected",
        "basis_transitions_delete_protected",
        "basis_assignments_update_protected",
        "basis_assignments_delete_protected",
        "ego_lifts_person_exercise",
        "ego_lift_audit",
        "ego_delete_guard",
    }
    or name.startswith(
        ("body_weight", "garmin_precision_", "ego_audit_", "workout_set_checks")
    )
}

CONFIG = """weight_basis TEXT NOT NULL CHECK(weight_basis IN ('not_configured','total','per_side')),
    capabilities INTEGER NOT NULL CHECK(capabilities BETWEEN 1 AND 7),
    target_sets INTEGER NOT NULL CHECK(target_sets BETWEEN 1 AND 1000),
    target_reps INTEGER CHECK(target_reps BETWEEN 1 AND 10000),
    target_duration_seconds INTEGER CHECK(target_duration_seconds BETWEEN 1 AND 359999),
    unit TEXT, notes TEXT NOT NULL CHECK(length(notes)<=2000),
    CHECK(((capabilities & 1)!=0)=(unit IS NOT NULL) AND
          (unit IS NULL OR (unit='lb' AND weight_basis!='not_configured'))),
    CHECK(((capabilities & 2)!=0)=(target_reps IS NOT NULL)),
    CHECK(((capabilities & 4)!=0)=(target_duration_seconds IS NOT NULL))"""

OBJECTS["exercise_defaults"] = f"""CREATE TABLE exercise_defaults (
    exercise_id TEXT PRIMARY KEY REFERENCES exercises(id) ON DELETE CASCADE,
    {CONFIG}
) STRICT"""
OBJECTS["routine_exercises"] = f"""CREATE TABLE routine_exercises (
    id TEXT PRIMARY KEY, person_id TEXT NOT NULL, routine_id TEXT NOT NULL,
    exercise_id TEXT NOT NULL REFERENCES exercises(id) ON DELETE RESTRICT,
    position INTEGER NOT NULL CHECK(position>=0),
    {CONFIG},
    FOREIGN KEY(routine_id,person_id) REFERENCES routines(id,person_id) ON DELETE RESTRICT,
    UNIQUE(routine_id,position)
) STRICT"""
OBJECTS["workout_sessions"] = """CREATE TABLE workout_sessions (
    id TEXT PRIMARY KEY, person_id TEXT NOT NULL REFERENCES people(id) ON DELETE RESTRICT,
    routine_id TEXT NOT NULL, routine_name TEXT NOT NULL, timezone TEXT NOT NULL,
    workout_date TEXT NOT NULL, occurred_at TEXT, started_at TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, finished_at TEXT,
    source TEXT NOT NULL CHECK(source IN ('historical','live')),
    status TEXT NOT NULL CHECK(status IN ('draft','preparing','completed')),
    revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
    original_digest TEXT,
    correction_revision INTEGER NOT NULL DEFAULT 0 CHECK(correction_revision>=0),
    entry_count INTEGER NOT NULL CHECK(entry_count>0),
    current_position INTEGER NOT NULL DEFAULT 0 CHECK(current_position BETWEEN 0 AND entry_count-1),
    UNIQUE(id,person_id),
    CHECK((source='live')=(started_at IS NOT NULL)),
    CHECK((status='completed')=(finished_at IS NOT NULL)),
    CHECK(status='completed' OR (correction_revision=0 AND
        ((source='live' AND status='draft' AND occurred_at IS NOT NULL)
         OR (source='historical' AND status='preparing'))))
) STRICT"""
OBJECTS["workout_entries"] = f"""CREATE TABLE workout_entries (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL, person_id TEXT NOT NULL,
    exercise_id TEXT NOT NULL REFERENCES exercises(id) ON DELETE RESTRICT,
    name TEXT NOT NULL, position INTEGER NOT NULL CHECK(position>=0),
    actual_weight_tenths_lb INTEGER CHECK(actual_weight_tenths_lb>=0),
    increase_next_time INTEGER CHECK(increase_next_time IN (0,1)),
    {CONFIG},
    CHECK((capabilities & 1)!=0 OR actual_weight_tenths_lb IS NULL),
    FOREIGN KEY(session_id,person_id) REFERENCES workout_sessions(id,person_id) ON DELETE RESTRICT,
    UNIQUE(session_id,position), UNIQUE(session_id,id,exercise_id)
) STRICT"""
OBJECTS["workout_corrections"] = PREVIOUS["workout_corrections"].replace(
    "workout_registry", "workout_sessions"
)
OBJECTS["basis_assignments"] = (
    PREVIOUS["basis_assignments"]
    .replace("workout_registry", "workout_sessions")
    .replace(
        "PRIMARY KEY(transition_id",
        """FOREIGN KEY(workout_id,entry_id,exercise_id)
    REFERENCES workout_entries(session_id,id,exercise_id) ON DELETE CASCADE,
    PRIMARY KEY(transition_id""",
    )
)
OBJECTS["ego_lifts"] = PREVIOUS["ego_lifts"].replace(
    "weight_meaning TEXT NOT NULL, ", ""
)
OBJECTS["ego_identity_immutable"] = PREVIOUS["ego_identity_immutable"].replace(
    "OR NEW.weight_meaning!=OLD.weight_meaning ", ""
)
OBJECTS["migration_evidence"] = """CREATE TABLE migration_evidence (
    kind TEXT NOT NULL, source_id TEXT NOT NULL, record_json TEXT NOT NULL,
    digest TEXT NOT NULL CHECK(length(digest)=64), PRIMARY KEY(kind,source_id)
) STRICT"""
OBJECTS["sessions_by_date"] = """CREATE INDEX sessions_by_date ON workout_sessions
    (person_id,status,workout_date DESC,occurred_at DESC,finished_at DESC,id DESC)"""
OBJECTS["entries_by_exercise"] = """CREATE INDEX entries_by_exercise ON workout_entries
    (person_id,exercise_id,session_id)"""


def guard(name, event, condition):
    """Fail closed even if a connection has no registered service functions."""
    OBJECTS[name] = (
        f"CREATE TRIGGER {name} BEFORE {event} WHEN {condition} "
        f"BEGIN SELECT RAISE(ABORT,'Protected {name}'); END"
    )


for op in ("insert", "update", "delete"):
    guard(
        "evidence_" + op,
        op + " ON migration_evidence",
        "1" if op == "insert" else "deletion_in_progress()=0",
    )
for op in ("insert", "update"):
    guard(
        "routine_basis_" + op,
        op + " ON routine_exercises",
        """NEW.weight_basis!='not_configured' AND NOT EXISTS(SELECT 1 FROM exercise_defaults
          WHERE exercise_id=NEW.exercise_id AND weight_basis=NEW.weight_basis)""",
    )
    key = "workout_sets_" + op + "_valid"
    OBJECTS[key] = PREVIOUS[key].replace("AND e.measurement_type='flex' ", "")
guard(
    "permanent_basis",
    "UPDATE ON exercise_defaults",
    "OLD.exercise_id!=NEW.exercise_id OR (OLD.weight_basis!='not_configured' AND OLD.weight_basis!=NEW.weight_basis)",
)
guard("permanent_defaults", "DELETE ON exercise_defaults", "deletion_in_progress()=0")
guard("session_insert", "INSERT ON workout_sessions", "NEW.status='completed'")
guard(
    "session_update",
    "UPDATE ON workout_sessions",
    """deletion_in_progress()=0 AND
      (OLD.id!=NEW.id OR OLD.person_id!=NEW.person_id OR OLD.source!=NEW.source
       OR OLD.routine_id!=NEW.routine_id OR OLD.routine_name!=NEW.routine_name
       OR OLD.timezone!=NEW.timezone OR OLD.started_at IS NOT NEW.started_at
       OR OLD.created_at!=NEW.created_at OR OLD.entry_count!=NEW.entry_count
       OR (OLD.status='completed' AND (correction_in_progress()=0 OR NEW.status!='completed'
         OR OLD.finished_at IS NOT NEW.finished_at OR NEW.correction_revision!=OLD.correction_revision+1)))""",
)
guard(
    "entry_insert",
    "INSERT ON workout_entries",
    """NOT EXISTS(SELECT 1 FROM workout_sessions
      WHERE id=NEW.session_id AND status!='completed' AND NEW.position<entry_count)""",
)
frozen = (
    "id",
    "person_id",
    "session_id",
    "exercise_id",
    "position",
    "name",
    "capabilities",
    "weight_basis",
    "unit",
    "target_sets",
    "target_reps",
    "target_duration_seconds",
    "notes",
)
guard(
    "entry_update",
    "UPDATE ON workout_entries",
    "deletion_in_progress()=0 AND ("
    + " OR ".join(f"OLD.{key} IS NOT NEW.{key}" for key in frozen)
    + " OR (correction_in_progress()=0 AND EXISTS(SELECT 1 FROM workout_sessions WHERE id=OLD.session_id AND status='completed')))",
)
for op, ref in (("insert", "NEW"), ("update", "OLD"), ("delete", "OLD")):
    guard(
        "frozen_sets_" + op,
        op + " ON workout_sets",
        ("deletion_in_progress()=0 AND " if op != "insert" else "")
        + ("correction_in_progress()=0 AND " if op == "update" else "")
        + f"""EXISTS(SELECT 1 FROM workout_entries e JOIN workout_sessions s ON s.id=e.session_id
          WHERE e.id={ref}.entry_id AND s.status='completed')""",
    )
guard(
    "confirmed_corrections",
    "INSERT ON workout_corrections",
    """(correction_in_progress()=0 AND deletion_in_progress()=0)
      OR NOT EXISTS(SELECT 1 FROM workout_sessions WHERE id=NEW.workout_id AND status='completed')""",
)
OBJECTS["unified_completion_validated"] = PREVIOUS[
    "unified_completion_validated"
].replace("AND e.measurement_type='flex' ", "")
