# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Person-owned local weigh-ins and exact daily-average moving trends.

Routes/importers own the transaction. Weight uses integer thousandths of a pound,
never binary floating point. Credentials are never passed to this SQLite layer.
"""

import re
from collections import deque
from datetime import date, datetime, timezone
from fractions import Fraction
from uuid import uuid4
from zoneinfo import ZoneInfo
from . import catalog as c, workouts as w, history as h


class InputError(c.ValidationError):
    """Associate a safe validation message with the relevant browser controls."""

    def __init__(self, message, *fields):
        super().__init__(message)
        self.fields = fields


def amount(value):
    """Convert bounded plain pounds to exact thousandths without Decimal rounding."""
    if isinstance(value, str) and len(value) <= 100:
        raw = value.strip()
        if re.fullmatch(r"(?:[0-9]+(?:\.[0-9]{0,3})?|\.[0-9]{1,3})", raw):
            whole, _, fraction = raw.partition(".")
            result = int(whole or "0") * 1000 + int(fraction.ljust(3, "0"))
            if 0 < result <= w.MAX_INTEGER:
                return result
    raise InputError(
        "Enter a positive body weight in pounds with at most three decimal places.",
        "weight",
    )


def timestamp(day, clock, zone, fold=""):
    """Use existing local-calendar/DST validation; body-weight time is required."""
    if not clock:
        raise c.ValidationError("Choose the measurement time.")
    _, _, instant = h.occurrence(day, clock, zone, fold)
    return (
        datetime.fromisoformat(instant)
        .astimezone(timezone.utc)
        .isoformat(timespec="microseconds")
    )


def record(db, person, identity):
    """Read by person AND permanent record ID; never fall back to another household member."""
    c.person(db, person, archived=True)
    row = db.execute(
        "SELECT * FROM body_weights WHERE id=? AND person_id=?", (identity, person)
    ).fetchone()
    if row is None:
        raise c.MissingRecord("Body-weight record not found for this person.")
    return dict(row)


def verify_audits(db, expected=None):
    """Validate all readings at maintenance or one affected chain before an edit."""
    import json
    from .storage import StorageError

    if expected is None:
        audits = db.execute("SELECT * FROM body_weight_audit ORDER BY record_id,revision")
    else:
        audits = db.execute(
            "SELECT * FROM body_weight_audit WHERE record_id=? ORDER BY revision",
            (expected["id"],),
        )
    try:
        chains = {}
        for audit in audits:
            before = json.loads(audit["before_json"]) if audit["before_json"] else None
            after = json.loads(audit["after_json"]) if audit["after_json"] else None
            previous, revision = chains.get(audit["record_id"], (None, 0))
            if audit["revision"] != revision + 1 or before != previous:
                raise ValueError("Body-weight audit chain mismatch")
            if datetime.fromisoformat(audit["changed_at"]).tzinfo is None:
                raise ValueError("Unaware body-weight audit")
            for record in (before, after):
                if record:
                    if (
                        record["id"] != audit["record_id"]
                        or record["person_id"] != audit["person_id"]
                    ):
                        raise ValueError("Body-weight audit ownership")
                    if (
                        datetime.fromisoformat(record["measured_at"]).tzinfo is None
                        or type(record["weight_milli_lb"]) is not int
                        or record["weight_milli_lb"] <= 0
                    ):
                        raise ValueError("Invalid body-weight value")
            chains[audit["record_id"]] = (after, audit["revision"])
        if expected is not None:
            if chains.get(expected["id"], (None, 0))[0] != expected or len(chains) != 1:
                raise ValueError("Body-weight audit does not match the previous record")
            return
        for identity, (last, _) in chains.items():
            actual = db.execute(
                "SELECT * FROM body_weights WHERE id=?", (identity,)
            ).fetchone()
            if (dict(actual) if actual else None) != last:
                raise ValueError("Body-weight effective value differs from audit")
        for record in db.execute("SELECT * FROM body_weights"):
            if record["id"] not in chains:
                raise ValueError("Missing body-weight audit")
    except (ValueError, TypeError, KeyError, RecursionError) as error:
        raise StorageError("Body-weight audit validation failed.") from error


def audit(db, person, identity, before, after):
    """Retain before/after records for deliberate edits, removals and Garmin updates."""
    if before is not None:
        verify_audits(db, before)
    revision = db.execute(
        "SELECT coalesce(max(revision),0)+1 FROM body_weight_audit WHERE record_id=?",
        (identity,),
    ).fetchone()[0]
    db.execute(
        "INSERT INTO body_weight_audit VALUES (?,?,?,?,?,?,?)",
        (
            uuid4().hex,
            identity,
            person,
            w.now().isoformat(),
            revision,
            h.json_text(before) if before else None,
            h.json_text(after) if after else None,
        ),
    )


def manual(db, person, values, zone, identity=None):
    """Create or deliberately revise only Manual data, checking stale-browser revisions."""
    c.person(db, person)
    weight = amount(values.get("weight", ""))
    try:
        instant = timestamp(
            w.field(values, "date"),
            w.field(values, "time"),
            zone,
            w.field(values, "fold"),
        )
    except c.ValidationError as exc:
        raise InputError(
            f"Weigh-in date and time. {exc}", "date", "time", "fold"
        ) from exc
    except OverflowError as exc:
        raise InputError(
            "Choose a weigh-in date and time within the supported time zone range.",
            "date",
            "time",
        ) from exc
    stamp = w.now().isoformat()
    before = record(db, person, identity) if identity else None
    if before:
        if before["source"] != "manual":
            raise c.ValidationError(
                "Garmin measurements retain their source; edit them in Garmin."
            )
        if values.get("revision") != str(before["revision"]):
            raise w.RevisionConflict("This weigh-in changed. Reload before editing.")
        db.execute(
            "UPDATE body_weights SET weight_milli_lb=?,measured_at=?,updated_at=?,revision=revision+1 WHERE id=? AND person_id=?",
            (weight, instant, stamp, identity, person),
        )
    else:
        identity = uuid4().hex
        db.execute(
            "INSERT INTO body_weights(id,person_id,weight_milli_lb,measured_at,source,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
            (identity, person, weight, instant, "manual", stamp, stamp),
        )
    audit(db, person, identity, before, record(db, person, identity))
    return identity


def remove(db, person, identity, values):
    """Delete only an acknowledged Manual record and append its retained audit."""
    before = record(db, person, identity)
    if before["source"] != "manual":
        raise c.ValidationError(
            "Garmin records cannot be removed as manual measurements."
        )
    if values.get("confirm") != "yes":
        raise InputError("Confirm removing this body-weight measurement.", "confirm")
    if values.get("revision") != str(before["revision"]):
        raise w.RevisionConflict("This weigh-in changed. Reload before removing.")
    audit(db, person, identity, before, None)
    db.execute(
        "DELETE FROM body_weights WHERE id=? AND person_id=?", (identity, person)
    )


def records(db, person, zone, values=None, *, include_lookback=False):
    """Fetch readings once, optionally including days needed by the first trend.

    Narrow the indexed timestamp scan conservatively. The exact day is always
    decided in local time, including across clock changes and offset differences.
    """
    c.person(db, person, archived=True)
    values = values or {}
    start, end = values.get("from", ""), values.get("to", "")
    source = values.get("source", "")
    order = values.get("order", "newest")
    if order not in ("newest", "oldest"):
        raise InputError("Choose newest or oldest first.", "order")
    if source not in ("", "manual", "garmin"):
        raise InputError("Choose Manual, Garmin or all sources.", "source")

    sql = "SELECT * FROM body_weights WHERE person_id=?"
    params = [person]
    if source:
        sql += " AND source=?"
        params.append(source)
    try:
        if start:
            first = h.parse_date(start).toordinal()
            if include_lookback:
                first = max(1, first - 29)
                start = date.fromordinal(first).isoformat()
            if first > 2:
                sql += " AND measured_at>=?"
                params.append(date.fromordinal(first - 2).isoformat())
        if end:
            last = h.parse_date(end).toordinal()
            if last + 3 <= date.max.toordinal():
                sql += " AND measured_at<?"
                params.append(date.fromordinal(last + 3).isoformat())
    except c.ValidationError as exc:
        raise InputError("Choose valid weigh-in filter dates.", "from", "to") from exc
    if end and values.get("from", "") > end:
        raise InputError("From date must not follow To date.", "from", "to")

    result = []
    local_zone = ZoneInfo(zone)
    for row in db.execute(sql + " ORDER BY measured_at,id", params):
        local = datetime.fromisoformat(row["measured_at"]).astimezone(local_zone)
        day = local.date().isoformat()
        if (start and day < start) or (end and day > end):
            continue
        result.append(
            dict(
                row,
                day=day,
                clock=local.strftime("%H:%M"),
                weight=display(row["weight_milli_lb"]),
            )
        )
    if order == "newest":
        result.reverse()
    return result


def display(value):
    """Readable exact pounds without exposing storage scaling or float artifacts."""
    return f"{value // 1000}.{value % 1000:03d}".rstrip("0").rstrip(".")


def workout_weight(db, person, workout):
    """Use the latest reading on the effective local day, including later corrections."""
    day = workout["workout_date"]
    rows = records(db, person, workout["timezone"], {"from": day, "to": day})
    return rows[0]["weight"] + " lb" if rows else "None"


def today_exists(db, person, zone):
    """Local data only: Garmin availability can never block the workout-start check."""
    day = w.now().astimezone(ZoneInfo(zone)).date().isoformat()
    return bool(records(db, person, zone, {"from": day, "to": day}))


def trends(rows):
    """Average readings within each day first, then observed daily means in 7/30 days.

    Missing days are omitted rather than treated as zero. Each observed day gets
    equal weight; individual readings stay intact and visible separately.
    """
    daily = {}
    for row in rows:
        daily.setdefault(row["day"], []).append(row["weight_milli_lb"])
    # The queues contain observed daily means only. Each mean enters and
    # leaves each window once. Integer ordinals also work at the year-one limit.
    windows = {7: deque(), 30: deque()}
    totals = {days: Fraction(0) for days in windows}
    result = []
    for day, weights in sorted(daily.items()):
        ordinal = h.parse_date(day).toordinal()
        mean = Fraction(sum(weights), len(weights))
        point = {"day": day, "daily": mean}
        for days, observations in windows.items():
            while observations and observations[0][0] <= ordinal - days:
                _, expired = observations.popleft()
                totals[days] -= expired
            observations.append((ordinal, mean))
            totals[days] += mean
            point[f"ma{days}"] = totals[days] / len(observations)
        result.append(point)
    return result
