# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Synthetic legacy/modern request comparison, never accepts a storage path."""

from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import date, timedelta
from time import perf_counter
from statistics import median
import json
from workout_tracker import (
    TARGET_SCHEMA_VERSION,
    create_app,
    catalog as c,
    history as h,
)
from workout_tracker.storage import initialize_storage, database_session
from workout_tracker.migrations import migrate_storage


def run():
    """Create disposable mixed-era results and time only response construction."""
    with TemporaryDirectory() as directory:
        root = Path(directory) / "synthetic"
        initialize_storage(root)
        migrate_storage(root, 9)
        with database_session(root, write=True) as db:
            person = c.create_person(db, "Synthetic")
            routine = c.create_routine(db, person, "Mixed")
            for name, kind in (("Row", "weight"), ("Plank", "time")):
                c.add_entry(
                    db,
                    person,
                    routine,
                    dict(
                        name=name,
                        measurement_type=kind,
                        target_sets="3" if kind == "weight" else "2",
                        target_reps="12",
                        seconds="45",
                        weight_basis="total",
                    ),
                )
            for index in range(300):
                form = h.prepare(
                    db,
                    person,
                    routine,
                    dict(
                        workout_date=(
                            date(2020, 1, 1) + timedelta(days=index)
                        ).isoformat(),
                        workout_time="",
                    ),
                    "UTC",
                )
                h.complete_historical(
                    db, person, form, dict(weight_0="60", seconds_1="60")
                )
        start = perf_counter()
        migrate_storage(root, TARGET_SCHEMA_VERSION)
        print(
            json.dumps(
                dict(
                    target=TARGET_SCHEMA_VERSION,
                    migration_ms=round((perf_counter() - start) * 1000, 3),
                )
            ),
            flush=True,
        )
        with database_session(root, write=True) as db:
            for index in range(300):
                form = h.prepare(
                    db,
                    person,
                    routine,
                    dict(
                        workout_date=(
                            date(2021, 1, 1) + timedelta(days=index)
                        ).isoformat(),
                        workout_time="",
                    ),
                    "UTC",
                )
                h.complete_historical(
                    db,
                    person,
                    form,
                    dict(
                        weight_0="70",
                        status_0_0="completed",
                        reps_0_0="12",
                        status_0_1="completed",
                        reps_0_1="10",
                        status_0_2="skipped",
                        status_1_0="completed",
                        seconds_1_0="62",
                        status_1_1="completed",
                        seconds_1_1="61",
                    ),
                )
        client = create_app(dict(TESTING=True, WORKOUT_DATA_ROOT=root)).test_client()
        for name, path in (
            ("Progress", f"/people/{person}/progress?range=all"),
            ("History", f"/people/{person}/history"),
        ):
            times = []
            for _ in range(11):
                start = perf_counter()
                response = client.get(path)
                assert response.status_code == 200
                times.append(round((perf_counter() - start) * 1000, 3))
            warm = sorted(times[1:])
            print(
                json.dumps(
                    dict(
                        operation=name,
                        first_ms=times[0],
                        median_ms=median(warm),
                        p95_ms=warm[-1],
                    )
                ),
                flush=True,
            )


if __name__ == "__main__":
    run()
