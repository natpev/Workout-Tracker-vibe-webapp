# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Local synthetic Flask benchmark. Run with PYTHONPATH=. python tools/performance.py.

Never accepts a path, account or URL. Emits only timings/SQL counts for fixed
scenarios, with no data values, file paths, queries or request details.
"""

import argparse
import json
from datetime import date, timedelta
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from workout_tracker import TARGET_SCHEMA_VERSION
from workout_tracker import (
    body_weight,
    catalog,
    create_app,
    ego_lifts,
    exercise_icons,
    garmin,
    history,
    storage,
    workouts,
)
from workout_tracker.migrations import migrate_storage


def measure(label, operation, repeats, setup=None):
    """First call separately, then median and nearest-rank p95 of warm runs."""
    timings = []
    for _ in range(repeats + 1):
        if setup:
            setup()
        start = perf_counter()
        operation()
        timings.append(1000 * (perf_counter() - start))
    first = timings.pop(0)
    values = first, median(timings), sorted(timings)[ceil(0.95 * repeats) - 1]
    print(json.dumps([label, *[round(value, 3) for value in values]]), flush=True)


def trend_benchmarks(repeats):
    """Isolate just the algorithm, without SQL, HTTP or Jinja costs."""
    for days in (1000, 3000):
        rows = [
            dict(
                day=(date(2020, 1, 1) + timedelta(days=i)).isoformat(),
                weight_milli_lb=150000 + i % 50,
            )
            for i in range(days)
        ]
        measure(f"Trends {days}", lambda: body_weight.trends(rows), repeats)


def diagnostic(label, operation):
    """Break a warm GET down with cProfile separately from wall-clock tests.

    Aggregate only allowlisted stages. Never print raw profiles (which can
    contain private paths). Grouped timings overlap when a stage calls SQL.
    """
    from cProfile import Profile
    from pstats import Stats

    profiler = Profile(timer=perf_counter)
    profiler.runcall(operation)
    sections = {
        "Effective history": {("history.py", "all_completed"), ("history.py", "page")},
        "Analytics": {
            ("analytics.py", "consistency"),
            ("weight_statistics.py", "summary"),
        },
        "Artwork": {("exercise_icons.py", "pairs")},
        "SVG validation": {("exercise_icons.py", "sanitize")},
        "Template": {("environment.py", "render")},
    }
    stats = Stats(profiler).stats
    stages = {}
    for title, targets in sections.items():
        elapsed = sum(
            data[3]
            for (name, _, function), data in stats.items()
            if (Path(name).name, function) in targets
        )
        if elapsed:
            stages[title] = round(1000 * elapsed, 3)
    sql = [(key, data) for (_, _, key), data in stats.items() if "sqlite3." in key]
    # sqlite3 reports C-level self time for execute/fetch and connection
    # operations. It cannot attribute all implicit row iteration separately.
    stages["SQL calls"] = sum(data[1] for key, data in sql if "'execute'" in key)
    stages["SQL ms"] = round(1000 * sum(data[2] for _, data in sql), 3)
    print(json.dumps(["Profile", label, stages]), flush=True)


def seed(root, workouts_per_kind, routine_count, ego_count, days):
    """Create real schema-14 history, corrections, artwork and audited measurements."""
    storage.initialize_storage(root)
    migrate_storage(root, TARGET_SCHEMA_VERSION)
    with storage.database_session(root, write=True) as db:
        person = catalog.create_person(db, "Synthetic")
        routines, exercises = [], []
        for i in range(routine_count):
            routine = catalog.create_routine(db, person, f"Routine {i}")
            routines.append(routine)
            for j in range(2):
                values = dict(
                    name=f"Movement {i} {j}",
                    measurement_type="flex",
                    capabilities=3,
                    target_sets="2",
                    target_reps="15",
                    weight_basis="total",
                )
                item = catalog.add_entry(db, person, routine, values)
                exercise = catalog.entry(db, person, routine, item)["exercise_id"]
                exercises.append(exercise)
                exercise_icons.update(
                    db,
                    exercise,
                    "start",
                    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path d="M0 0L10 10"/></svg>',
                )

        # Avoid entering a future time on runs before 08:00 UTC.
        now = workouts.now()
        today = now.date()
        clock = min(now.strftime("%H:%M"), "08:00")
        for i in range(workouts_per_kind):
            routine = routines[i % routine_count]
            sid, _ = workouts.start(db, person, routine, "UTC")
            first = workouts.entries(db, person, sid)[0]
            workouts.finish(
                db,
                person,
                sid,
                dict(
                    automatic_sets="yes",
                    revision="0",
                    entry_id=first["id"],
                    current_position="0",
                    weight="40",
                    reps_0="12",
                    reps_1="0",
                ),
            )
            when = dict(
                workout_date=(today - timedelta(days=i + 1)).isoformat(),
                workout_time="",
            )
            form = history.prepare(db, person, routine, when, "UTC")
            values = dict(
                weight_0="42",
                status_0_0="completed",
                status_0_1="skipped",
                reps_0_0="10",
                status_1_0="skipped",
                status_1_1="skipped",
            )
            wid = history.complete_historical(db, person, form, values)
            if i % 5 == 0:
                history.correct(
                    db,
                    person,
                    wid,
                    dict(
                        values,
                        **when,
                        confirm="yes",
                        correction_revision="0",
                        reps_0_0="11",
                    ),
                )
        for i in range(ego_count):
            ego_lifts.save(
                db,
                person,
                exercises[i % 2],
                dict(weight="35", repetitions="6", submission_id=uuid4().hex),
            )
        for i in range(days):
            day = (today - timedelta(days=i)).isoformat()
            if i % 2:
                garmin.import_weights(
                    db,
                    person,
                    [
                        dict(
                            measured_at=day + "T08:00:00.000000+00:00",
                            weight_milli_lb=220500,
                            source_value='{"unit":"g","value":"100000"}',
                        )
                    ],
                )
            else:
                body_weight.manual(
                    db, person, dict(date=day, time=clock, weight="201.123"), "UTC"
                )
    return person, routines[0], exercises[0]


def check(response, status=200):
    """A validation error or redirect must not count as a page-load success."""
    if response.status_code != status:
        raise RuntimeError(f"Unexpected synthetic HTTP status {response.status_code}")
    return response


def field(response, key):
    """Read a synthetic hidden field without printing tokens or response data."""
    import re

    pattern = rb'name="' + key.encode() + rb'" value="([^"]+)"'
    return re.search(pattern, response.data)[1].decode()


def pages(root, size, repeats):
    """Exercise real HTTP routes without LAN latency. Each write checks its result."""
    dimensions = {
        "small": (5, 2, 20, 20),
        "large": (150, 20, 5000, 1000),
        "extended": (150, 20, 5000, 3000),
    }[size]
    print(json.dumps([size, dimensions]), flush=True)
    person, routine, exercise = seed(root, *dimensions)
    app = create_app(
        dict(
            TESTING=True,
            WORKOUT_DATA_ROOT=root,
            WORKOUT_TIMEZONE="UTC",
            SECRET_KEY="synthetic",
            TRUSTED_HOSTS=["localhost"],
        )
    )
    client = app.test_client()
    prefix = f"/people/{person}"
    editor = f"{prefix}/routines/{routine}"
    record = f"{prefix}/ego-lifts/record/{exercise}"

    if size == "extended":
        # Only the body-weight page changes. This may take minutes on old releases.
        measure(
            "Body weight 3000", lambda: check(client.get(prefix + "/weight")), repeats
        )
        return

    def session_check():
        with storage.database_session(root) as db:
            db.execute("SELECT 1").fetchone()

    measure("Ordinary session", session_check, repeats)
    measure("Full verification", lambda: storage.inspect_storage(root), repeats)
    with storage.database_session(root) as db:

        def integrity():
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("Synthetic database integrity failed")

        measure("SQLite integrity", integrity, repeats)
    routes = {
        "People": "/people",
        "Dashboard": prefix,
        "Library": prefix + "/exercises",
        "Routine editor": editor,
        "History": prefix + "/history",
        "Progress": prefix + f"/progress?exercise={exercise}&range=all",
        "Body weight": prefix + "/weight",
        "Ego selection": prefix + f"/ego-lifts?exercise={exercise}",
        "Ego recording": record,
        "Ego History": prefix + f"/ego-history?exercise={exercise}",
        "Settings": f"/settings?person_id={person}",
    }
    for label, url in routes.items():
        measure(label, lambda url=url: check(client.get(url)), repeats)

    csrf = field(check(client.get("/people")), "csrf_token")
    # Discard each previous draft outside the timer so every start creates a new snapshot.
    started = []

    def start():
        response = check(
            client.post(editor + "/start", data=dict(csrf_token=csrf)), 303
        )
        started.append(response.location)

    def discard():
        if started:
            with storage.database_session(root, write=True) as db:
                workouts.discard(
                    db,
                    person,
                    started[-1].split("/")[-1],
                    dict(revision="0", confirm="yes"),
                )

    measure("Start", start, repeats, discard)
    draft = started[-1]
    measure("Workout entry", lambda: check(client.get(draft)), repeats)
    measure("Next exercise", lambda: check(client.get(draft + "?position=1")), repeats)
    entry = field(check(client.get(draft)), "entry_id")
    revision = 0

    def autosave():
        nonlocal revision
        data = dict(
            csrf_token=csrf,
            automatic_sets="yes",
            entry_id=entry,
            current_position="0",
            weight="40",
            reps_0=str(1 + revision),
            revision=str(revision),
        )
        response = check(client.post(draft + "/draft", data=data))
        revision += 1
        if response.json["revision"] != revision:
            raise RuntimeError("Failed draft write")

    measure("Autosave", autosave, repeats)
    data = dict(csrf_token=csrf, exercise_id=exercise, weight="40.99", repetitions="6")

    def sign():
        data["submission"] = field(check(client.get(record)), "submission")

    measure(
        "Record Ego Lift",
        lambda: check(client.post(record, data=data), 303),
        repeats,
        sign,
    )

    for label in ("Dashboard", "Library", "History", "Progress", "Ego selection"):
        diagnostic(label, lambda label=label: check(client.get(routes[label])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "scenario",
        choices=["all", "trends", "small", "large", "extended"],
        default="all",
        nargs="?",
    )
    parser.add_argument("--repeats", type=int, choices=range(2, 21), default=4)
    args = parser.parse_args()
    if args.scenario in ("all", "trends"):
        trend_benchmarks(args.repeats)
    for size in ("small", "large", "extended"):
        if args.scenario in ("all", size):
            with TemporaryDirectory() as temp:
                pages(Path(temp) / "storage", size, args.repeats)
