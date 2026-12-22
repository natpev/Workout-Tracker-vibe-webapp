# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Schema 15 adds derived results without changing any released source object."""

from .ego_schema import EGO_OBJECTS

ADDITIONS = {}
for source, original in (
    ("live", "workout_entries"),
    ("historical", "historical_entries"),
):
    table = f"normalized_{source}_entries"
    ADDITIONS[table] = f"""CREATE TABLE {table} (
        entry_id TEXT PRIMARY KEY REFERENCES {original}(id) ON DELETE CASCADE,
        workout_id TEXT NOT NULL REFERENCES workout_registry(id) ON DELETE CASCADE,
        person_id TEXT NOT NULL REFERENCES people(id) ON DELETE RESTRICT,
        revision INTEGER NOT NULL CHECK(revision>=0),
        result_json TEXT NOT NULL
    ) STRICT"""
    ADDITIONS[table + "_workout"] = (
        f"CREATE INDEX {table}_workout ON {table}(workout_id,person_id)"
    )
    for operation in ("INSERT", "UPDATE", "DELETE"):
        name = table + "_" + operation.lower()
        ADDITIONS[name] = f"""CREATE TRIGGER {name} BEFORE {operation} ON {table}
            WHEN normalization_in_progress()=0 AND deletion_in_progress()=0
            BEGIN SELECT RAISE(ABORT,'Normalized history is maintained by the history service'); END"""
NORMALIZED_OBJECTS = EGO_OBJECTS | ADDITIONS


def upgrade(db):
    """Run only on the isolated candidate after all older migrations."""
    from .normalized_history import refresh

    db.create_function("normalization_in_progress", 0, lambda: 0)
    db.create_function("deletion_in_progress", 0, lambda: 0)
    for sql in ADDITIONS.values():
        db.execute(sql)
    db.execute("PRAGMA user_version=15")
    import sqlite3

    prior_factory = db.row_factory
    db.row_factory = sqlite3.Row
    try:
        for workout in db.execute(
            "SELECT id,person_id FROM workout_registry"
        ).fetchall():
            refresh(db, workout[1], workout[0])
    finally:
        db.row_factory = prior_factory
