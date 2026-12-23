# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Storage safeguards called by the CLI and Flask factory.

Explicit initialization creates a new external storage directory. Startup
only reads existing storage. Phase 2 services use validated, locked connections
to write definitions; only the separate migration module may change a schema.
This module uses pathlib, SQLite and POSIX locking/syncing for configured storage.
"""

import hashlib
import json
import fcntl
from contextlib import contextmanager
import os
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from .schema import PHASE2_TABLES
from .library_schema import LIBRARY_OBJECTS
from .deletion_schema import DELETION_OBJECTS
from .defaults_schema import DEFAULT_OBJECTS
from .combined_schema import COMBINED_OBJECTS
from .basis_schema import BASIS_OBJECTS
from .final_schema import FINAL_OBJECTS
from .interface_schema import INTERFACE_OBJECTS
from .icon_size_schema import ICON_SIZE_OBJECTS
from .unified_schema import UNIFIED_OBJECTS
from .ego_schema import EGO_OBJECTS
from .normalized_schema import NORMALIZED_OBJECTS
from .native_schema import OBJECTS as NATIVE_OBJECTS
from .workout_schema import WORKOUT_OBJECTS
from .history_schema import HISTORY_OBJECTS

SCHEMA_VERSION = 1  # Explicit first install starts at the original foundation schema.
APPLICATION_ID = 0x5754524B
REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
DIRECTORIES = ("data", "archives", "backups", "config", "logs")
TABLES = {
    "storage_metadata": """CREATE TABLE storage_metadata (
        singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
        storage_id TEXT NOT NULL UNIQUE
    ) STRICT""",
    "schema_migrations": """CREATE TABLE schema_migrations (
        version INTEGER PRIMARY KEY,
        name TEXT NOT NULL
    ) STRICT""",
}


# These are released DDL definitions, never cached inspection results. Only
# schemas 2–4 layer additional objects on top of earlier application tables.
RELEASED_OBJECTS = {
    1: TABLES,
    2: TABLES | PHASE2_TABLES,
    3: TABLES | PHASE2_TABLES | WORKOUT_OBJECTS,
    4: TABLES | PHASE2_TABLES | WORKOUT_OBJECTS | HISTORY_OBJECTS,
    5: TABLES | LIBRARY_OBJECTS,
    6: TABLES | DELETION_OBJECTS,
    7: TABLES | DEFAULT_OBJECTS,
    8: TABLES | COMBINED_OBJECTS,
    9: TABLES | BASIS_OBJECTS,
    10: TABLES | FINAL_OBJECTS,
    11: TABLES | INTERFACE_OBJECTS,
    12: TABLES | ICON_SIZE_OBJECTS,
    13: TABLES | UNIFIED_OBJECTS,
    14: TABLES | EGO_OBJECTS,
    15: TABLES | NORMALIZED_OBJECTS,
    16: TABLES | NATIVE_OBJECTS,
}


class StorageError(RuntimeError):
    """Report unsafe storage without exposing private filesystem paths to HTTP."""


def storage_root(value):
    """Validate an absolute external path without creating it or following links.

    Configuration comes from the CLI or environment. Reject links even when they
    point inside storage so an operator cannot accidentally select another tree.
    """
    if not value or not Path(value).is_absolute():
        raise StorageError("Set WORKOUT_DATA_ROOT to an absolute external directory.")
    root = Path(os.path.abspath(value))
    if root == REPOSITORY_ROOT or REPOSITORY_ROOT in root.parents:
        raise StorageError("Storage must be outside the repository.")
    for part in (root, *root.parents):
        if part.is_symlink():
            raise StorageError("Storage paths must not contain symbolic links.")
    return root


def _regular_file(path):
    """Require an existing ordinary file; never create a missing database."""
    if path.is_symlink() or not path.is_file():
        raise StorageError("A required storage file is missing or unsafe.")


def _sync_directory(path):
    """Persist directory entries after first-install files are published on Linux."""
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _unique_object(pairs):
    """Reject duplicate manifest keys rather than silently selecting the last one."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise StorageError("The active database manifest has duplicate fields.")
        result[key] = value
    return result


def _selection(root, selection=None, database_override=None):
    """Read only the bounded manifest and file identities under the root lock.

    A restore changes the manifest. Replacing a file under the same name also
    changes its device/inode pair, unlike an ordinary SQLite commit. Recovery
    forms need this identity even if the database contents are damaged.
    """
    for name in DIRECTORIES:
        directory = root / name
        if directory.is_symlink() or not directory.is_dir():
            raise StorageError("The persistent storage layout is incomplete or unsafe.")
    manifest_path = root / "config" / "active.json"
    _regular_file(manifest_path)
    if manifest_path.stat().st_size > 4096:
        raise StorageError("The active database manifest is too large.")
    raw = manifest_path.read_bytes()
    manifest = (
        json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        if selection is None
        else selection
    )
    if not isinstance(manifest, dict) or set(manifest) != {"database", "storage_id"}:
        raise StorageError("The active database manifest has invalid fields.")
    storage_id = manifest["storage_id"]
    if not isinstance(storage_id, str) or not re.fullmatch(r"[0-9a-f]{32}", storage_id):
        raise StorageError("The active database identity is invalid.")
    filename = manifest["database"]
    if not isinstance(filename, str) or not (
        filename == f"schema-1-{storage_id}.sqlite3"
        or re.fullmatch(
            rf"schema-(?:[23456789]|10|11|12|13|14|15|16)-{storage_id}-[0-9a-f]{{32}}\.sqlite3",
            filename,
        )
    ):
        raise StorageError("The active database selection is invalid or unsupported.")
    database = (
        database_override if database_override is not None else root / "data" / filename
    )
    _regular_file(database)
    manifest_stat = manifest_path.stat()
    db_stat = database.stat()
    identity = (
        manifest_stat.st_dev,
        manifest_stat.st_ino,
        db_stat.st_dev,
        db_stat.st_ino,
    )
    generation = hashlib.sha256(raw + repr(identity).encode("ascii")).hexdigest()
    return storage_id, filename, database, generation


def dataset_generation(root):
    """Bind browser forms and the durable restore journal to a selected file."""
    try:
        return _selection(root)[3]
    except (ValueError, OSError, RecursionError) as error:
        raise StorageError("Cannot identify the active database.") from error


def form_generation(value):
    """Issue forms against the same generation as the data shown in the page."""
    from flask import g

    if not hasattr(g, "dataset_generation"):
        with storage_lock(value) as root:
            g.dataset_generation = dataset_generation(root)
    return g.dataset_generation


def _restored_generation(root, storage_id, version, generation):
    """A running Flask worker can follow explicit restores, never arbitrary swaps.

    Successful restores record the old and new file identities durably before
    releasing the exclusive lock. Even a worker idle across multiple restores
    must be able to follow that entire chain. A migration requires a restart.
    """
    from flask import current_app
    from .operations import read_state

    previous_id, previous_version, previous = current_app.extensions["active_database"]
    if previous_id != storage_id or previous_version != version:
        raise StorageError(
            "Storage identity or version changed. Restart after maintenance."
        )
    if generation == previous:
        return False
    successors = {
        record["previous_generation"]: record["generation"]
        for record in read_state(root)["restores"].values()
        if record["status"] == "succeeded"
        and isinstance(record.get("previous_generation"), str)
        and isinstance(record.get("generation"), str)
    }
    while previous in successors:
        previous = successors.pop(previous)
    if previous != generation:
        raise StorageError(
            "Unexpected database replacement. Check the active selection."
        )
    return True


def _check_schema(connection, storage_id, filename):
    """Check exact DDL before enabling application triggers, even on ordinary writes."""
    if connection.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
        raise StorageError("The database belongs to another application.")
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version not in RELEASED_OBJECTS:
        raise StorageError(
            "Unsupported schema version; automatic migration is disabled."
        )
    # Validate actual DDL, not just a version marker that could be wrong.
    expected = RELEASED_OBJECTS[version]
    objects = connection.execute(
        "SELECT name, sql FROM sqlite_schema WHERE substr(name, 1, 7) != 'sqlite_'"
    ).fetchall()
    if not filename.startswith(f"schema-{version}-"):
        raise StorageError("The selected filename and schema version disagree.")
    if len(objects) != len(expected) or dict(objects) != expected:
        raise StorageError("The database schema does not match this release.")
    if connection.execute("SELECT * FROM storage_metadata").fetchall() != [
        (1, storage_id)
    ]:
        raise StorageError("The database identity does not match its manifest.")
    names = (
        "foundation",
        "people_and_routines",
        "workout_tracking",
        "history_and_corrections",
        "shared_exercise_library",
        "permanent_deletion",
        "exercise_defaults",
        "combined_weight_duration",
        "weight_basis_transition",
        "actual_repetitions_and_permanent_basis",
        "exercise_interface_and_icons",
        "larger_exercise_icons",
        "unified_sets_and_body_weight",
        "ego_lifts_and_garmin_precision",
        "normalized_legacy_history",
        "canonical_workouts",
    )
    migrations = list(enumerate(names[:version], 1))
    if (
        connection.execute(
            "SELECT * FROM schema_migrations ORDER BY version"
        ).fetchall()
        != migrations
    ):
        raise StorageError("The database migration record is unsupported.")
    return version


def _verify_contents(connection, version):
    """Check all data pages, foreign keys, snapshots and audit chains read-only."""
    from .maintenance import logical_check_connection

    if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise StorageError("Database integrity verification failed.")
    if connection.execute("PRAGMA foreign_key_check").fetchall():
        raise StorageError("Database foreign key verification failed.")
    if version >= 7:
        defaults = connection.execute(
            "SELECT count(*) FROM exercise_defaults"
        ).fetchone()[0]
        if (
            defaults
            != connection.execute("SELECT count(*) FROM exercises").fetchone()[0]
        ):
            raise StorageError(
                "Every global exercise must have exactly one defaults row."
            )
    connection.row_factory = sqlite3.Row
    if version == 10:
        from .final_schema import validate_final

        validate_final(connection)
    logical_check_connection(connection, version)


@contextmanager
def _open_checked(root, *, full, write=False, selection=None, database_override=None):
    """Check the actual connection used by the caller, with the root lock held.

    Only active application sessions can choose lightweight checks. The full
    read-only maintenance path also supports an isolated candidate or snapshot.
    """
    from flask import current_app, g, has_request_context

    connection = None
    try:
        try:
            storage_id, filename, database, generation = _selection(
                root, selection, database_override
            )
            # All supported schemas use rollback journals. A sidecar means interrupted or foreign
            # storage: refuse it rather than recovering/modifying anything at startup.
            for suffix in ("-journal", "-wal", "-shm"):
                if os.path.lexists(str(database) + suffix):
                    raise StorageError(
                        "Database sidecars require operator investigation."
                    )
            # SQLite can create WAL/SHM sidecars even for mode=ro readers of a WAL
            # database. Reject WAL header versions before opening SQLite, so startup
            # cannot implicitly recover or change the original storage layout.
            with database.open("rb") as handle:
                header = handle.read(20)
            if (
                not header.startswith(b"SQLite format 3\x00")
                or header[18:20] != b"\x01\x01"
            ):
                raise StorageError(
                    "Database header is damaged or uses unsupported WAL mode."
                )
            mode = "rw" if write else "ro"
            connection = sqlite3.connect(
                database.as_uri() + f"?mode={mode}", uri=True, timeout=5
            )
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA trusted_schema = OFF")
            connection.execute("PRAGMA query_only = ON")
            version = _check_schema(connection, storage_id, filename)
            isolated = selection is not None or database_override is not None
            active_request = has_request_context() and not isolated
            if active_request:
                if getattr(g, "dataset_generation", generation) != generation:
                    raise StorageError(
                        "Storage changed during the request. Reload before editing."
                    )
                if _restored_generation(root, storage_id, version, generation):
                    full = True
            if full or isolated:
                _verify_contents(connection, version)
            if active_request:
                # The anchor detects unexpected switches. It never replaces any
                # per-session path, identity, schema or transaction checks.
                current_app.extensions["active_database"] = (
                    storage_id,
                    version,
                    generation,
                )
                g.dataset_generation = generation
                g.active_schema_version = version
        except (
            OSError,
            ValueError,
            TypeError,
            LookupError,
            RecursionError,
            OverflowError,
            sqlite3.Error,
        ) as error:
            raise StorageError(
                "Storage cannot be read or verified; no replacement was created."
            ) from error
        yield (
            connection,
            dict(
                storage_id=storage_id,
                schema_version=version,
                database=database,
                generation=generation,
            ),
        )
    finally:
        if connection is not None:
            connection.close()


def _inspect_unlocked(value, *, selection=None, database_override=None):
    """Comprehensive check for startup, readiness, CLI and maintenance operations."""
    with _open_checked(
        storage_root(value),
        full=True,
        selection=selection,
        database_override=database_override,
    ) as (_, details):
        return details


def initialize_storage(value):
    """Create a brand-new storage tree for an explicitly confirmed first install.

    The CLI obtains confirmation before calling this function. Exclusive mkdir
    reserves the entire tree: even an empty pre-existing directory is refused.
    Failures deliberately leave evidence in place and never delete or retry over
    it. There is no migration, restore, or overwrite path in Phase 1.
    """
    root = storage_root(value)
    try:
        root.mkdir(mode=0o700, exist_ok=False)
        for name in DIRECTORIES:
            (root / name).mkdir(mode=0o700)
        storage_id = uuid4().hex
        filename = f"schema-1-{storage_id}.sqlite3"
        database = root / "data" / filename
        # Reserve the filename exclusively with private permissions before SQLite
        # opens it. Only this newly reserved file may be initialized.
        with database.open("xb"):
            database.chmod(0o600)
        connection = sqlite3.connect(database)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA synchronous = FULL")
            connection.execute("PRAGMA journal_mode = DELETE")
            with connection:
                for statement in TABLES.values():
                    connection.execute(statement)
                connection.execute(
                    "INSERT INTO storage_metadata VALUES (1, ?)", (storage_id,)
                )
                connection.execute(
                    "INSERT INTO schema_migrations VALUES (1, 'foundation')"
                )
                connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        finally:
            connection.close()
        with database.open("rb") as handle:
            os.fsync(handle.fileno())
        _sync_directory(root / "data")
        # The active selection is published only after the database is durable.
        # A hard link publishes the complete file atomically and refuses overwrite.
        pending = root / "config" / "active.pending"
        descriptor = os.open(pending, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, "w") as handle:
            json.dump({"database": filename, "storage_id": storage_id}, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(pending, root / "config" / "active.json")
        pending.unlink()
        _sync_directory(root / "config")
        _sync_directory(root)
        _sync_directory(root.parent)
    except (OSError, sqlite3.Error) as error:
        raise StorageError(
            "Initialization refused or interrupted. Inspect existing storage; nothing was overwritten."
        ) from error
    return inspect_storage(root)


@contextmanager
def storage_lock(value, *, exclusive=False, nonblocking=False):
    """Coordinate every app connection and migration using a directory flock.

    Locking the persistent root inode avoids creating lock files at startup and
    remains stable when active.json is atomically replaced. Writers serialize;
    migration refuses active readers/writers. External SQLite tools are outside
    this protocol and must be stopped before maintenance.
    """
    root = storage_root(value)
    descriptor = None
    try:
        descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        operation = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
        if nonblocking:
            operation |= fcntl.LOCK_NB
        fcntl.flock(descriptor, operation)
        if exclusive:
            # A browser form is tied to the selected dataset. Check inside the
            # root lock so a concurrent restore cannot slip between check/write.
            from flask import has_request_context, g, abort

            if has_request_context() and getattr(g, "dataset_generation", None):
                if g.dataset_generation != dataset_generation(root):
                    abort(
                        409,
                        description="The selected database changed. Reload this page before editing.",
                    )
        yield root
    except (OSError, sqlite3.Error) as error:
        raise StorageError(
            "Storage is unavailable or busy; no replacement was created."
        ) from error
    finally:
        if descriptor is not None:
            os.close(descriptor)


def inspect_storage(value, *, app=None):
    """Verify storage read-only under the shared app/migration lock."""
    with storage_lock(value):
        details = _inspect_unlocked(value)
        if app is not None:
            app.extensions["active_database"] = (
                details["storage_id"],
                details["schema_version"],
                details["generation"],
            )
        return {key: details[key] for key in ("storage_id", "schema_version")}


def request_schema(value):
    """Reuse this request's verified display version. Never use it to authorize SQL."""
    from flask import g

    if not hasattr(g, "active_schema_version"):
        with database_session(value, minimum_version=1) as connection:
            return connection.execute("PRAGMA user_version").fetchone()[0]
    return g.active_schema_version


@contextmanager
def database_session(value, *, write=False, minimum_version=2):
    """Routes/services use one validated supported-schema connection per transaction.

    Browser -> route -> service -> this connection. A write takes an exclusive
    root lock before SQLite BEGIN IMMEDIATE; migration cannot pass it. No
    connection outlives the lock or can accidentally create a missing database.
    """
    with (
        storage_lock(value, exclusive=write) as root,
        _open_checked(root, full=False, write=write) as (connection, details),
    ):
        if details["schema_version"] < minimum_version:
            raise StorageError(
                "An explicit migrate-storage upgrade is required for this operation."
            )
        connection.row_factory = sqlite3.Row
        # Schema 6+ deletion guards use this function. Only verified project
        # DDL can run with trusted schema enabled.
        connection.create_function("deletion_in_progress", 0, lambda: 0)
        connection.create_function("correction_in_progress", 0, lambda: 0)
        connection.create_function("normalization_in_progress", 0, lambda: 0)
        if details["schema_version"] >= 6:
            connection.execute("PRAGMA trusted_schema=ON")
        connection.execute("PRAGMA synchronous=FULL")
        if write:
            connection.execute("PRAGMA query_only=OFF")
            connection.execute("BEGIN IMMEDIATE")
        try:
            yield connection
            if write:
                connection.commit()
        except Exception:
            connection.rollback()
            raise


def load_signing_key(value):
    """Read explicitly provisioned session material; never generate it on startup.

    CLI migration and Flask both use this check so a bad key cannot leave a
    newly selected database with unusable forms. Secret bytes never reach logs.
    """
    key = storage_root(value) / "config" / "session.key"
    try:
        _regular_file(key)
        if key.stat().st_mode & 0o077 or key.stat().st_size != 64:
            raise StorageError("Session signing key permissions or size are unsafe.")
        value = key.read_text()
        if not re.fullmatch(r"[0-9a-f]{64}", value):
            raise StorageError("Session signing key is invalid.")
        return value
    except OSError as error:
        raise StorageError(
            "Session signing key is unavailable; startup did not create one."
        ) from error
