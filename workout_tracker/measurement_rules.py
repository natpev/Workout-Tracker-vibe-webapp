# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Read the lifetime convention even while Weight is disabled."""


def assigned(db, exercise):
    row = db.execute(
        "SELECT weight_basis FROM exercise_defaults WHERE exercise_id=?", (exercise,)
    ).fetchone()
    return row[0] if row and row[0] != "not_configured" else None


LABELS = {
    "not_configured": "Not Configured",
    "total": "Total Weight",
    "per_side": "Per Hand / Side",
}


def label(value):
    """Return a fixed display label; unknown values are not silently classified."""
    return LABELS.get(value, "Not Configured")
