# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Publish private inventory and outcomes alongside retained selection manifests."""

from datetime import datetime, timezone
import os
from uuid import uuid4

from .storage import _sync_directory


def begin():
    return dict(
        timestamp=datetime.now(timezone.utc).isoformat(),
        target_schema=16,
        checks=[],
        warnings=[],
        discrepancies=[],
        outcome="pending",
    )


def publish(root, token, report, outcome):
    """Write only allowlisted counters, IDs and diagnostics. Never serialize exceptions."""
    from .migrations import _write_manifest

    pending = root / "archives" / f"migration-{uuid4().hex}.pending"
    path = root / "archives" / f"migration-16-{token}.json"
    report["outcome"] = outcome
    _write_manifest(pending, report)
    os.replace(pending, path)
    _sync_directory(path.parent)


def results(report, destination):
    src = report["stage15_counts"]
    c = report["conversions"]
    report["destination_counts"] = destination
    report["cases"] = {
        1: dict(
            legacy_completed=c["legacy_completed"],
            entries_with_inferred_reps=len(report["inferred"]),
        ),
        2: dict(recorded_duration_entries=c["timed"]),
        3: dict(skipped_weight_entries=c["skipped_weight"]),
        4: dict(
            deleted_sessions=c["discarded_sessions"],
            deleted_entries=c["discarded_entries"],
        ),
        5: dict(
            defaults=c["exercise_defaults_converted"],
            overrides=c["routine_exercises_converted"],
        ),
        6: dict(
            submitted_forms=c["submitted_forms"],
            preserved_snapshots=c["submitted_snapshots"],
            deleted_forms=c["unused_forms"],
            deleted_snapshots=c["unused_snapshots"],
        ),
        7: dict(converted_revisions=destination["workout_corrections"]),
        8: dict(preserved_assignments=destination["basis_assignments"]),
        9: "Weight meaning removed from current tables",
        10: dict(
            retired_results=src["normalized_live_entries"]
            + src["normalized_historical_entries"]
        ),
        11: dict(
            manual_workouts=src["historical_workouts"],
            entries=src["historical_entries"],
        ),
        12: dict(resumable=c["drafts"]),
        13: dict(retired_forms=src["historical_forms"]),
        14: dict(repointed_sessions=src["workout_registry"]),
        15: dict(native_sets=destination["workout_sets"]),
        16: "Capability constraints verified",
        17: "Occurrence dates and nullable times compared",
        18: dict(permanent_assignments=src["exercise_weight_basis"]),
        19: "Retired schema objects absent",
        20: "See checks and outcome",
        21: dict(
            retired_prompts=src["workout_weighin_prompts"],
            body_weights=destination["body_weights"],
        ),
    }
