# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Official Garmin Personal API transport, private credentials and idempotent sync.

Official references and limits are recorded in docs/GARMIN.md. Network work runs
outside the storage lock; only a short validated import transaction blocks writers.
Secrets live in private external JSON, never in SQLite or downloadable snapshots.
"""
import base64
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from uuid import uuid4
from zoneinfo import ZoneInfo
from . import catalog as c, workouts as w, body_weight as b
from .storage import (
    storage_lock,
    storage_root,
    dataset_generation,
    database_session,
    _regular_file,
    _sync_directory,
    StorageError,
)

BASE = "https://personal.connectapi.garmin.com"
TOKEN = "/personalapitoken-service/personal-api/personal-api-key/token"
WEIGHTS = "/weight-service/weight/all/{start}/{end}"
STATE_FILE = "garmin-private.json"


class GarminError(c.ValidationError):
    """Only fixed nonsecret messages may cross the browser/log boundary."""

    def __init__(self, message, *, unauthorized=False, retry_after=900):
        """Carry safe display text and retry hints without credentials or raw API data."""
        super().__init__(message)
        self.unauthorized = unauthorized
        self.retry_after = retry_after


class NoRedirect(HTTPRedirectHandler):
    """Authorization headers must never follow redirects to another origin."""

    def redirect_request(self, *args, **kwargs):
        """Refuse redirects so an Authorization header cannot leave the official origin."""
        return None


def request(path, authorization, *, method="GET"):
    """Fixed official HTTPS origin, no redirects, bounded time and response bytes."""
    if not path.startswith("/") or "\n" in authorization or "\r" in authorization:
        raise GarminError("Invalid Garmin request configuration.")
    # Token exchange returns a plain-text JWT; weight endpoints return JSON.
    # Choose by the fixed endpoint, without changing credentials or token caching.
    accept = "*/*" if path == TOKEN else "application/json"
    req = Request(
        BASE + path,
        data=b"" if method == "POST" else None,
        headers={"Authorization": authorization, "Accept": accept},
        method=method,
    )
    try:
        with build_opener(NoRedirect()).open(req, timeout=10) as response:
            chunks = []
            length = 0
            deadline = time.monotonic() + 20
            while True:
                if time.monotonic() > deadline:
                    raise GarminError("Garmin timed out. Local records are unchanged.")
                block = response.read1(65536)
                if not block:
                    break
                length += len(block)
                if length > 2 * 1024 * 1024:
                    raise GarminError(
                        "Garmin returned too much data; use a shorter synchronization range."
                    )
                chunks.append(block)
            return b"".join(chunks).decode("utf-8")
    except HTTPError as error:
        # Only the numeric status is safe to publish. Never include the remote
        # reason, URL, headers or response body, which could echo credentials.
        status = f"HTTP {error.code}"
        if error.code in (401, 403):
            raise GarminError(
                f"Garmin rejected the credentials ({status}). Replace or verify the Personal API key.",
                unauthorized=True,
            ) from None
        delay = 900
        if error.code == 429:
            header = (error.headers or {}).get("Retry-After", "")
            if re.fullmatch(r"[0-9]{1,8}", header):
                delay = max(delay, int(header))
            else:
                from email.utils import parsedate_to_datetime

                try:
                    delay = max(
                        delay,
                        int((parsedate_to_datetime(header) - w.now()).total_seconds()),
                    )
                except (ValueError, TypeError, OverflowError):
                    pass
            raise GarminError(
                f"Garmin is limiting requests ({status}). Synchronization will retry later.",
                retry_after=delay,
            ) from None
        if error.code == 406:
            raise GarminError(
                f"Garmin rejected the requested response format ({status}). Local records are unchanged."
            ) from None
        raise GarminError(
            f"Garmin is unavailable ({status}). Local records are unchanged."
        ) from None
    except (URLError, TimeoutError, OSError, UnicodeError):
        raise GarminError(
            "Garmin could not be reached. Local records are unchanged."
        ) from None


def obtain(key):
    """Garmin returns a plain JWT, not JSON; re-obtain rather than refresh a token."""
    token = request(TOKEN, "ApiKey " + key, method="POST").strip()
    try:
        payload = token.split(".")[1]
        payload += "=" * ((-len(payload)) % 4)
        expiration = json.loads(base64.urlsafe_b64decode(payload))["exp"]
        if (
            type(expiration) not in (int, float)
            or not w.now().timestamp() < expiration <= w.now().timestamp() + 86460
        ):
            raise ValueError()
    except (ValueError, KeyError, IndexError, TypeError):
        raise GarminError("Garmin returned an invalid access token.") from None
    # Reading exp is only a cache expiry hint. HTTPS/official API authentication
    # remains authoritative; this does not claim local JWT signature verification.
    return token, expiration


def read(root):
    """Read private state without mutation; callers already own the root lock."""
    path = root / "config" / STATE_FILE
    if not os.path.lexists(path):
        return {"version": 1, "people": {}}
    try:
        _regular_file(path)
        if path.stat().st_mode & 0o077 or path.stat().st_size > 2 * 1024 * 1024:
            raise ValueError()
        state = json.loads(path.read_text())
        if state.get("version") != 1 or not isinstance(state.get("people"), dict):
            raise ValueError()
        for person, item in state["people"].items():
            if not re.fullmatch("[0-9a-f]{32}", person) or not isinstance(item, dict):
                raise ValueError()
            if (
                type(item.get("connected", False)) is not bool
                or type(item.get("automatic", False)) is not bool
            ):
                raise ValueError()
            if "connect_intent" in item and not re.fullmatch(
                "[0-9a-f]{32}", item["connect_intent"]
            ):
                raise ValueError()
            for secret in ("key", "token"):
                if secret in item and (
                    not isinstance(item[secret], str) or len(item[secret]) > 16384
                ):
                    raise ValueError()
            if item.get("connected") and (
                not item.get("key")
                or not re.fullmatch("[0-9a-f]{32}", item.get("generation", ""))
            ):
                raise ValueError()
            for field in (
                "last_attempt",
                "last_success",
                "next_attempt",
                "retry_not_before",
            ):
                if (
                    item.get(field)
                    and datetime.fromisoformat(item[field]).tzinfo is None
                ):
                    raise ValueError()
            if "interval_hours" in item and (
                type(item["interval_hours"]) is not int
                or not 1 <= item["interval_hours"] <= 168
            ):
                raise ValueError()
        return state
    except (OSError, ValueError, TypeError):
        raise StorageError(
            "Private Garmin configuration cannot be verified; it was preserved."
        ) from None


def write(root, state):
    """Publish a mode-0600 replacement atomically; never put secrets in backup names."""
    pending = root / "config" / ("garmin-" + uuid4().hex + ".pending")
    try:
        descriptor = os.open(
            pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
        )
        with os.fdopen(descriptor, "w") as handle:
            json.dump(state, handle, sort_keys=True)
            # Never replace readable settings with a file the reader would reject.
            if handle.tell() > 2 * 1024 * 1024:
                raise StorageError("Private Garmin settings are too large to save.")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(pending, root / "config" / STATE_FILE)
        _sync_directory(root / "config")
    finally:
        if pending.exists():
            pending.unlink()


def public(value, person):
    """Allowlist status fields only; saved keys/tokens never reach a template/JSON API."""
    with storage_lock(value) as root:
        item = read(root)["people"].get(person, {})
    return {
        key: item.get(key)
        for key in (
            "connected",
            "last_attempt",
            "last_success",
            "error",
            "automatic",
            "interval_hours",
            "next_attempt",
        )
    }


def connect(value, person, key, zone="Etc/UTC"):
    """Register intent under the cross-process lock before contacting Garmin.

    The random ID only orders connection changes. It does not replace the
    generation used by sync until a new key is verified. A killed worker leaves
    an inert ID, never a lock or an unverified key. The next request replaces it.
    """
    if (
        not isinstance(key, str)
        or not 1 <= len(key.strip()) <= 4096
        or any(ord(char) < 32 for char in key)
    ):
        raise GarminError("Enter a valid Personal API key.")
    root = storage_root(value)
    intent = uuid4().hex
    # A write session holds the exclusive root lock and checks the form's
    # selected database under it. The only changes here are to the private file.
    with database_session(root, write=True, minimum_version=13) as db:
        c.person(db, person)
        state = read(root)
        item = state["people"].setdefault(person, dict(connected=False))
        item["connect_intent"] = intent
        write(root, state)

    error = None
    try:
        token, expires = obtain(key.strip())
        if not token or len(token) > 16384:
            raise GarminError("Garmin returned an invalid access token.")
    except GarminError as failure:
        error = failure
    except Exception:
        # Even unexpected transport errors might contain the API key.
        error = GarminError("Garmin verification stopped unexpectedly. Please retry.")

    with database_session(root, write=True, minimum_version=13) as db:
        c.person(db, person)
        state = read(root)
        old = state["people"].get(person, {})
        if old.get("connect_intent") != intent:
            raise GarminError("A newer Garmin connection change replaced this request.")
        if error:
            del old["connect_intent"]
            old.update(error=str(error))
        else:
            state["people"][person] = dict(
                key=key.strip(),
                token=token,
                expires=expires,
                generation=uuid4().hex,
                connected=True,
                last_attempt=old.get("last_attempt"),
                last_success=old.get("last_success"),
                error=None,
                automatic=old.get("automatic", False),
                interval_hours=old.get("interval_hours", 6),
                timezone=zone,
                next_attempt=w.now().isoformat(),
                claim=None,
            )
        write(root, state)
    if error:
        raise error from None


def disconnect(value, person):
    """Replace credentials, sync generation and pending connect ID together."""
    root = storage_root(value)
    with database_session(root, write=True, minimum_version=13) as db:
        c.person(db, person)
        state = read(root)
        old = state["people"].get(person, {})
        state["people"][person] = dict(
            connected=False,
            generation=uuid4().hex,
            last_attempt=old.get("last_attempt"),
            last_success=old.get("last_success"),
            error=None,
            automatic=False,
            interval_hours=6,
            next_attempt=None,
            claim=None,
        )
        write(root, state)


def schedule(value, person, enabled, hours):
    """Persist explicit opt-in and a bounded interval; scheduled errors back off safely."""
    hours = c.integer(hours, "Sync interval hours", 1, 168)
    with storage_lock(value, exclusive=True) as root:
        state = read(root)
        item = state["people"].get(person)
        if not item or not item.get("connected"):
            raise GarminError(
                "Connect Garmin before enabling automatic synchronization."
            )
        item.update(
            automatic=enabled, interval_hours=hours, next_attempt=w.now().isoformat()
        )
        write(root, state)


def measurement_time(value):
    """Normalize Garmin epoch milliseconds or aware ISO text without float rounding.

    Microseconds are the precision of our existing permanent timestamp identities.
    Reject finer nonzero precision rather than merging two distinct measurements.
    The lower date bound also rejects Unix seconds accidentally supplied as ms.
    """
    if type(value) in (int, Decimal):
        milliseconds = Decimal(value)
        if (
            not milliseconds.is_finite()
            or not 315532800000 <= milliseconds <= 253402300799999
        ):
            raise ValueError()
        # Check source digits before Decimal context rounding can hide a tiny
        # fractional remainder beyond our microsecond identity precision.
        digits = milliseconds.as_tuple()
        if digits.exponent < -3 and any(digits.digits[digits.exponent + 3 :]):
            raise ValueError()
        microseconds = milliseconds * 1000
        if microseconds != microseconds.to_integral_value():
            raise ValueError()
        moment = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(
            microseconds=int(microseconds)
        )
    elif isinstance(value, str) and len(value) <= 64:
        fraction = re.search(r"[.,](\d+)", value)
        if fraction and any(digit != "0" for digit in fraction[1][6:]):
            raise ValueError()
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if moment.tzinfo is None:
            raise ValueError()
    else:
        raise ValueError()
    moment = moment.astimezone(timezone.utc)
    if not datetime(1980, 1, 1, tzinfo=timezone.utc) <= moment <= w.now():
        raise ValueError()
    return moment.isoformat(timespec="microseconds")


def decoded_weights(raw):
    """Validate an entire individual-reading batch before any SQLite writes.

    The /all wire response uses grams, including when timestamps are ISO strings.
    Never infer units from weight magnitude or timestamp representation. The public
    DateWeightDTO prose disagrees with this wire format; see docs/GARMIN.md.
    Preserve original grams with an explicit unit marker in the existing TEXT field.
    """
    try:
        rows = json.loads(raw, parse_float=Decimal)
        if not isinstance(rows, list) or len(rows) > 20000:
            raise ValueError()
        result = {}
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError()
            instant = measurement_time(row["timestampGMT"])
            value = row["weight"]
            if type(value) not in (int, Decimal):
                raise ValueError()
            grams = Decimal(value)
            # A conservative 1–700 kg import envelope catches unit mistakes and
            # impossible body weights. Never reinterpret a rejected value as kg.
            if not grams.is_finite() or not 1000 <= grams <= 700000:
                raise GarminError(
                    "Garmin returned a weight outside the supported 1–700 kg range in grams; nothing was imported."
                )
            milli = int(
                (grams / Decimal("453.59237")).quantize(
                    Decimal("0.1"), rounding=ROUND_HALF_UP
                )
                * 1000
            )
            measurement = dict(
                measured_at=instant,
                weight_milli_lb=milli,
                source_value=json.dumps(
                    dict(unit="g", value=str(value)),
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            )
            if instant in result:
                previous = Decimal(json.loads(result[instant]["source_value"])["value"])
                if previous != grams:
                    raise GarminError(
                        "Garmin returned conflicting measurements at one timestamp; nothing was imported."
                    )
                continue
            result[instant] = measurement
        return list(result.values())
    except GarminError:
        raise
    except (ValueError, KeyError, TypeError, ArithmeticError, RecursionError):
        raise GarminError(
            "Garmin returned invalid weight data; nothing was imported."
        ) from None


def import_weights(db, person, rows):
    """Idempotent person/source/timestamp upsert; Manual readings are never touched."""
    c.person(db, person)
    count = 0
    stamp = w.now().isoformat()
    for row in rows:
        external = "timestamp:" + row["measured_at"]
        old = db.execute(
            "SELECT * FROM body_weights WHERE person_id=? AND source='garmin' AND external_id=?",
            (person, external),
        ).fetchone()
        if old:
            before = dict(old)
            if all(before[key] == row[key] for key in row):
                continue
            # Older releases stored untagged source values under a different unit
            # assumption. Preserve those records and audits; never mass-correct
            # existing imports merely because the parser changed in this release.
            if not (before["source_value"] or "").startswith('{"unit":"g",'):
                if before["weight_milli_lb"] == row["weight_milli_lb"]:
                    continue
                raise GarminError(
                    "An existing Garmin reading uses the older import format and needs review; no records were changed."
                )
            db.execute(
                "UPDATE body_weights SET weight_milli_lb=?,source_value=?,updated_at=?,revision=revision+1 WHERE id=?",
                (row["weight_milli_lb"], row["source_value"], stamp, old["id"]),
            )
            identity = old["id"]
        else:
            before = None
            identity = uuid4().hex
            db.execute(
                "INSERT INTO body_weights(id,person_id,weight_milli_lb,measured_at,source,external_id,source_value,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    identity,
                    person,
                    row["weight_milli_lb"],
                    row["measured_at"],
                    "garmin",
                    external,
                    row["source_value"],
                    stamp,
                    stamp,
                ),
            )
        b.audit(db, person, identity, before, b.record(db, person, identity))
        count += 1
    return count


def start_background(value, person, zone, generation):
    """Start only after the new workout commits. A killed worker leaves a bounded lease."""
    from threading import Thread

    def run():
        try:
            sync(value, person, zone, workout_generation=generation)
        except Exception:
            # The shared worker records sanitized failures. Never expose credentials
            # through an unhandled background exception or delay workout entry.
            return

    try:
        worker = Thread(target=run, name="workout-garmin", daemon=True)
        worker.start()
        return worker
    except (RuntimeError, OSError):
        return None


def sync(value, person, zone, *, scheduled=False, workout_generation=None):
    """Claim briefly, release lock for HTTPS, then import atomically if still connected."""
    root = storage_root(value)
    # Recheck the date, generation and last attempt under the same cross-process
    # lock that publishes the claim. No network request runs in this transaction.
    with database_session(root, write=True, minimum_version=13) as db:
        c.person(db, person)
        generation = dataset_generation(root)
        state = read(root)
        item = state["people"].get(person, {})
        if workout_generation is not None:
            if generation != workout_generation or not item.get("connected"):
                return 0
            last = item.get("last_attempt")
            if last and datetime.fromisoformat(last) > w.now() - timedelta(hours=12):
                return 0
            if b.today_exists(db, person, zone):
                return 0
        if not item.get("connected"):
            raise GarminError("Connect Garmin before synchronizing.")
        if item.get("claim") and datetime.fromisoformat(
            item["last_attempt"]
        ) > w.now() - timedelta(minutes=5):
            raise GarminError("A Garmin synchronization is already in progress.")
        if (
            item.get("retry_not_before")
            and datetime.fromisoformat(item["retry_not_before"]) > w.now()
        ):
            raise GarminError(
                "Garmin retry is deferred until the displayed next attempt; local records remain available."
            )
        if scheduled and (
            not item.get("automatic")
            or datetime.fromisoformat(item["next_attempt"]) > w.now()
        ):
            return 0
        claim = uuid4().hex
        item.update(claim=claim, last_attempt=w.now().isoformat(), error=None)
        settings = dict(item)
        write(root, state)
    try:
        token = settings.get("token")
        if not token or settings.get("expires", 0) <= w.now().timestamp() + 3600:
            token, expires = obtain(settings["key"])
        else:
            expires = settings["expires"]
        day = w.now().astimezone(ZoneInfo(settings.get("timezone", zone))).date()
        path = WEIGHTS.format(
            start=(day - timedelta(days=29)).isoformat(), end=day.isoformat()
        )
        try:
            raw = request(path, "Bearer " + token)
        except GarminError as error:
            if not error.unauthorized:
                raise error from None
            token, expires = obtain(settings["key"])
            raw = request(path, "Bearer " + token)
        rows = decoded_weights(raw)
        with database_session(value, write=True, minimum_version=13) as db:
            latest = read(root)["people"].get(person, {})
            if (
                dataset_generation(root) != generation
                or latest.get("generation") != settings["generation"]
                or latest.get("claim") != claim
            ):
                raise GarminError(
                    "Garmin connection changed; synchronization was canceled."
                )
            count = import_weights(db, person, rows)
        with storage_lock(value, exclusive=True) as root:
            state = read(root)
            item = state["people"].get(person, {})
            if (
                item.get("generation") == settings["generation"]
                and item.get("claim") == claim
            ):
                item.update(
                    token=token,
                    expires=expires,
                    claim=None,
                    retry_not_before=None,
                    failures=0,
                    last_success=w.now().isoformat(),
                    error=None,
                    next_attempt=(
                        w.now() + timedelta(hours=item["interval_hours"])
                    ).isoformat(),
                )
                write(root, state)
        return count
    except BaseException as failure:
        # Rollbacks and cleanup also cover programming errors and cancellation
        # (KeyboardInterrupt/SystemExit). Never display an exception's raw text.
        # A killed process cannot run cleanup; its five-minute lease is reclaimable
        # above, and the claim/generation check prevents a late worker importing.
        error = (
            failure
            if isinstance(failure, GarminError)
            else GarminError(
                "Garmin synchronization stopped unexpectedly. Local records are preserved; retry later."
            )
        )
        with storage_lock(value, exclusive=True) as root:
            state = read(root)
            item = state["people"].get(person, {})
            if (
                item.get("generation") == settings["generation"]
                and item.get("claim") == claim
            ):
                failures = item.get("failures", 0) + 1
                delay = max(
                    error.retry_after, min(21600, 900 * 2 ** min(failures - 1, 5))
                )
                retry = (w.now() + timedelta(seconds=delay)).isoformat()
                item.update(
                    claim=None,
                    error=str(error),
                    failures=failures,
                    retry_not_before=retry,
                    next_attempt=retry,
                )
                if error.unauthorized:
                    item["connected"] = False
                write(root, state)
        if not isinstance(failure, Exception):
            raise
        raise error from None


def tick(value, zone):
    """Independent scheduler calls network jobs after releasing its backup lock."""
    with database_session(value) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] < 13:
            return
        people = [r[0] for r in db.execute("SELECT id FROM people WHERE archived=0")]
    for person in people:
        info = public(value, person)
        if (
            not info.get("connected")
            or not info.get("automatic")
            or (
                info.get("next_attempt")
                and datetime.fromisoformat(info["next_attempt"]) > w.now()
            )
        ):
            continue
        try:
            sync(value, person, zone, scheduled=True)
        except (GarminError, StorageError):
            pass


def rounded_existing(row):
    """Round verified original grams once; older untagged imports retain their unit meaning."""
    original = row["weight_milli_lb"]
    try:
        source = json.loads(row["source_value"] or "")
        grams = Decimal(source["value"])
        if (
            source["unit"] != "g"
            or not grams.is_finite()
            or not 1000 <= grams <= 700000
        ):
            raise ValueError()
    except (ValueError, TypeError, KeyError, ArithmeticError):
        return (
            int((Decimal(original) / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
            * 100
        )
    exact = grams / Decimal("453.59237")
    rounded = int(exact.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) * 1000)
    if abs(exact * 1000 - original) > Decimal("0.5") and original != rounded:
        raise StorageError(
            "Garmin source metadata disagrees with a stored reading; precision migration requires review."
        )
    return rounded


def round_existing(db):
    """Explicit candidate migration only: append precision revisions, never touch Manual records."""
    old_factory = db.row_factory
    db.row_factory = sqlite3.Row
    try:
        for row in db.execute(
            "SELECT * FROM body_weights WHERE source='garmin'"
        ).fetchall():
            before = dict(row)
            weight = rounded_existing(before)
            if weight == before["weight_milli_lb"]:
                continue
            db.execute(
                "UPDATE body_weights SET weight_milli_lb=?,updated_at=?,revision=revision+1 WHERE id=?",
                (weight, w.now().isoformat(), before["id"]),
            )
            b.audit(
                db,
                before["person_id"],
                before["id"],
                before,
                b.record(db, before["person_id"], before["id"]),
            )
    finally:
        db.row_factory = old_factory


def verify_rounding(source, candidate):
    """Validate the narrowly authorized precision change and every pre-existing audit cell."""
    import sqlite3

    factories = source.row_factory, candidate.row_factory
    source.row_factory = candidate.row_factory = sqlite3.Row
    try:
        before = {
            r["id"]: dict(r) for r in source.execute("SELECT * FROM body_weights")
        }
        after = {
            r["id"]: dict(r) for r in candidate.execute("SELECT * FROM body_weights")
        }
        if before.keys() != after.keys():
            raise StorageError("Migration changed body-weight identities.")
        changed_count = 0
        for identity, row in before.items():
            expected = (
                rounded_existing(row)
                if row["source"] == "garmin"
                else row["weight_milli_lb"]
            )
            changed = expected != row["weight_milli_lb"]
            changed_count += int(changed)
            projected = dict(after[identity])
            if projected["weight_milli_lb"] != expected or projected["revision"] != row[
                "revision"
            ] + int(changed):
                raise StorageError("Unauthorized body-weight migration change.")
            for key, value in row.items():
                if (
                    key not in ("weight_milli_lb", "revision")
                    and (key != "updated_at" or not changed)
                    and projected[key] != value
                ):
                    raise StorageError("Migration changed body-weight source metadata.")
        if (
            candidate.execute("SELECT count(*) FROM body_weight_audit").fetchone()[0]
            != source.execute("SELECT count(*) FROM body_weight_audit").fetchone()[0]
            + changed_count
        ):
            raise StorageError(
                "Migration created unexpected body-weight audit revisions."
            )
        for row in source.execute("SELECT * FROM body_weight_audit"):
            saved = candidate.execute(
                "SELECT * FROM body_weight_audit WHERE id=?", (row["id"],)
            ).fetchone()
            if saved is None or tuple(row) != tuple(saved):
                raise StorageError(
                    "Migration changed a pre-existing body-weight audit."
                )
    finally:
        source.row_factory, candidate.row_factory = factories
