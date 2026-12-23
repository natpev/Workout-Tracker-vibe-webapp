# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Workout-start synchronization uses disposable storage and a controlled transport."""

from datetime import timedelta
from threading import Barrier, Event
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest

from workout_tracker import garmin as g, body_weight as body, catalog, create_app
from workout_tracker.storage import database_session, dataset_generation
from test_garmin_sync import connected, private
from test_unified_measurements import unified_root
from test_workout_http import fields


def worker(root, person):
    return g.start_background(root, person, "UTC", dataset_generation(root))


@pytest.mark.parametrize(
    "mode",
    [
        "manual",
        "scheduled",
        "failure",
        "backoff",
        "active",
        "today",
        "disconnected",
        "expired",
    ],
)
def test_start_gate(unified_root, mode):
    root = unified_root
    person = connected(root)
    now = g.w.now()
    if mode == "scheduled":
        g.schedule(root, person, True, "6")
    if mode in ("manual", "scheduled", "failure"):
        with patch.object(g, "request", return_value="[]") as transport:
            if mode == "failure":
                transport.side_effect = TimeoutError()
                with pytest.raises(g.GarminError):
                    g.sync(root, person, "UTC")
            else:
                g.sync(root, person, "UTC", scheduled=mode == "scheduled")
            transport.assert_called_once()
    if mode == "disconnected":
        g.disconnect(root, person)
    if mode == "today":
        with database_session(root, write=True) as db:
            body.manual(
                db,
                person,
                dict(date=now.date().isoformat(), time="00:00", weight="155"),
                "UTC",
            )
    with g.storage_lock(root, exclusive=True) as locked:
        state = g.read(locked)
        item = state["people"][person]
        if mode in ("failure", "manual", "scheduled"):
            item.update(
                retry_not_before=None,
                last_attempt=(now - timedelta(hours=11)).isoformat(),
            )
        if mode == "active":
            item.update(claim="owned", last_attempt=now.isoformat())
        if mode == "backoff":
            item.update(retry_not_before=(now + timedelta(days=1)).isoformat())
        if mode == "expired":
            item.update(last_attempt=(now - timedelta(hours=13)).isoformat())
        g.write(locked, state)
    with patch.object(g, "request", return_value="[]") as transport:
        worker(root, person).join(5)
        assert transport.call_count == int(mode == "expired")


def test_entry_before_network_returns(unified_root):
    root = unified_root
    person = connected(root)
    with database_session(root, write=True) as db:
        routine = catalog.create_routine(db, person, "Start")
        catalog.add_entry(
            db,
            person,
            routine,
            dict(name="Test", capabilities=2, target_sets="2", target_reps="15"),
        )
    client = create_app(
        dict(TESTING=True, WORKOUT_DATA_ROOT=root, WORKOUT_TIMEZONE="UTC")
    ).test_client()
    path = f"/people/{person}/routines/{routine}"
    started, release = Event(), Event()

    def timeout(*args):
        started.set()
        release.wait(10)
        raise TimeoutError()

    workers = []
    launch = g.start_background
    with (
        patch.object(g, "request", side_effect=timeout) as transport,
        patch.object(
            g, "start_background", side_effect=lambda *a: workers.append(launch(*a))
        ),
    ):
        try:
            response = client.post(
                path + "/start", data=fields(client.get(path)), follow_redirects=True
            )
            assert started.wait(3) and b"workout-form" in response.data
            assert private(root, person)["claim"]
            launch(root, person, "UTC", dataset_generation(root)).join(3)
            assert client.get(response.request.path).status_code == 200
            assert transport.call_count == 1
        finally:
            release.set()
            for thread in workers:
                thread.join(5)
        assert private(root, person)["error"]
        assert private(root, person)["claim"] is None


def test_summary_uses_last_local_measurement(unified_root):
    with database_session(unified_root, write=True) as db:
        a = catalog.create_person(db, "A")
        b = catalog.create_person(db, "B")
        for person, day, time, amount in [
            (a, "01", "10:00", "150"),
            (a, "02", "04:59", "151.123"),
            (b, "02", "04:59", "180"),
            (a, "02", "05:00", "200"),
        ]:
            body.manual(
                db, person, dict(date="2020-01-" + day, time=time, weight=amount), "UTC"
            )

        def weight(day):
            return body.workout_weight(
                db, a, dict(timezone="America/New_York", workout_date="2020-01-" + day)
            )

        assert weight("01") == "151.123 lb"
        assert weight("02") == "200 lb"
        assert weight("03") == "None"


def test_concurrent_start_posts_share_one_draft_and_one_attempt(unified_root):
    """Race two independent CSRF sessions against the same optional transport."""
    root = unified_root
    person = connected(root)
    with database_session(root, write=True) as db:
        original_weights = list(map(tuple, db.execute("SELECT * FROM body_weights")))
        routine = catalog.create_routine(db, person, "Race")
        catalog.add_entry(
            db,
            person,
            routine,
            dict(name="Exercise", capabilities=2, target_sets="1", target_reps="15"),
        )
    app = create_app(dict(TESTING=True, WORKOUT_DATA_ROOT=root, WORKOUT_TIMEZONE="UTC"))
    path = f"/people/{person}/routines/{routine}"
    ready = Barrier(2)
    waiting, release = Event(), Event()
    workers = []
    launch = g.start_background

    def post():
        client = app.test_client()
        token = fields(client.get(path))
        ready.wait(timeout=10)
        return client.post(path + "/start", data=token)

    def slow_transport(*args):
        waiting.set()
        release.wait(15)
        return "[]"

    with (
        patch.object(g, "request", side_effect=slow_transport) as transport,
        patch.object(
            g, "start_background", side_effect=lambda *a: workers.append(launch(*a))
        ),
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        try:
            responses = [pool.submit(post) for _ in range(2)]
            assert waiting.wait(10)
            # Both redirects must arrive while the mocked network is still blocked.
            results = [future.result(timeout=5) for future in responses]
            assert all(response.status_code == 303 for response in results)
            locations = sorted(response.location for response in results)
            assert locations[1] == locations[0] + "/resume"
            assert len(workers) == transport.call_count == 1
            assert private(root, person)["claim"]
        finally:
            release.set()
            for thread in workers:
                thread.join(5)
    assert private(root, person)["claim"] is None
    with database_session(root) as db:
        assert (
            db.execute(
                "SELECT count(*) FROM workout_sessions WHERE status='draft'"
            ).fetchone()[0]
            == 1
        )
        assert list(map(tuple, db.execute("SELECT * FROM body_weights"))) == original_weights
