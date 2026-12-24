# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Explicit known-schema -> target-2-through-16 candidate migration called only by the CLI.

Reads the original SQLite database and copies it with SQLite's backup API.
Only the new candidate receives DDL. Fully validated candidates are selected by
atomic manifest replacement under the same root lock used by every app request.
No backup/restore/scheduler interface or automatic startup migration lives here.
"""

import hashlib
import json
import os
import sqlite3
from uuid import uuid4

from .schema import PHASE2_TABLES
from .workout_schema import WORKOUT_TABLES, WORKOUT_OBJECTS
from .history_schema import HISTORY_TABLES, HISTORY_OBJECTS
from .storage import StorageError, _inspect_unlocked, _sync_directory, storage_lock, load_signing_key


def _digest(path):
    """Hash original bytes without writing them; detect unsupported external edits."""
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _upgrade_candidate(connection, target_version=2):
    """Add the requested known schema only to a copied candidate in one transaction."""
    if target_version > 15:
        raise StorageError("Native conversion requires a verified schema 15 intermediate.")
    connection.execute("PRAGMA foreign_keys=" + ("OFF" if target_version >= 5 else "ON"))
    connection.execute("PRAGMA synchronous=FULL")
    connection.execute("BEGIN IMMEDIATE")
    try:
        current = connection.execute("PRAGMA user_version").fetchone()[0]
        if current == 1:
            for statement in PHASE2_TABLES.values():
                connection.execute(statement)
            connection.execute("INSERT INTO schema_migrations VALUES (2, 'people_and_routines')")
        if current < 3 and target_version >= 3:
            for statement in WORKOUT_OBJECTS.values():
                connection.execute(statement)
            connection.execute("INSERT INTO schema_migrations VALUES (3, 'workout_tracking')")
        if current < 4 and target_version >= 4:
            for statement in HISTORY_OBJECTS.values():
                connection.execute(statement)
            # Original completed rows are not touched; the registry only links
            # them for future correction ownership. Counts are checked below.
            connection.execute("INSERT INTO workout_registry(id,person_id,live_session_id) SELECT id,person_id,id FROM workout_sessions WHERE status='completed'")
            connection.execute("INSERT INTO schema_migrations VALUES (4, 'history_and_corrections')")
        if current < 5 and target_version >= 5:
            from .library_schema import upgrade_library
            upgrade_library(connection)
            connection.execute("INSERT INTO schema_migrations VALUES (5, 'shared_exercise_library')")
        if current < 6 and target_version >= 6:
            from .deletion_schema import upgrade_deletion
            upgrade_deletion(connection)
            connection.execute("INSERT INTO schema_migrations VALUES (6, 'permanent_deletion')")
        if current < 7 and target_version >= 7:
            from .defaults_schema import upgrade_defaults
            upgrade_defaults(connection)
            connection.execute("INSERT INTO schema_migrations VALUES (7, 'exercise_defaults')")
        if current < 8 and target_version >= 8:
            from .combined_schema import upgrade_combined
            upgrade_combined(connection)
            connection.execute("INSERT INTO schema_migrations VALUES (8, 'combined_weight_duration')")
        if current < 9 and target_version >= 9:
            from .basis_schema import upgrade_basis
            upgrade_basis(connection)
            connection.execute("INSERT INTO schema_migrations VALUES (9, 'weight_basis_transition')")
        if current < 10 and target_version >= 10:
            from .final_schema import upgrade_final
            upgrade_final(connection)
            connection.execute("INSERT INTO schema_migrations VALUES (10, 'actual_repetitions_and_permanent_basis')")
        if current < 11 and target_version >= 11:
            from .interface_schema import upgrade_interface
            upgrade_interface(connection)
            connection.execute("INSERT INTO schema_migrations VALUES (11, 'exercise_interface_and_icons')")
        if current < 12 and target_version >= 12:
            from .icon_size_schema import upgrade_icon_size
            upgrade_icon_size(connection)
            connection.execute("INSERT INTO schema_migrations VALUES (12, 'larger_exercise_icons')")
        if current < 13 and target_version >= 13:
            from .unified_schema import upgrade_unified
            upgrade_unified(connection)
            connection.execute("INSERT INTO schema_migrations VALUES (13, 'unified_sets_and_body_weight')")
        if current < 14 and target_version >= 14:
            from .ego_schema import upgrade_ego
            upgrade_ego(connection)
            connection.execute("INSERT INTO schema_migrations VALUES (14, 'ego_lifts_and_garmin_precision')")
        if current < 15 and target_version >= 15:
            from .normalized_schema import upgrade
            upgrade(connection)
            connection.execute("INSERT INTO schema_migrations VALUES (15, 'normalized_legacy_history')")
        connection.execute(f"PRAGMA user_version={target_version}")
        connection.commit()
    except Exception:
        connection.rollback()
        raise



def authorized_configuration_changes(source, target_version, protected):
    """Declare exact previously approved transitions; new ones require reviewed code.

    This is intentionally not a CLI bypass. Each item identifies identity, field,
    original value, intended value and approval reason, then both comparison layers
    verify it. Current schema-13→14 upgrades authorize NO configuration changes.
    """
    allowed = {}
    if (
        source.execute("PRAGMA user_version").fetchone()[0] == 9
        and target_version >= 10
    ):
        for (table, identity), fields in protected.items():
            if table == "routine_exercises":
                exercise = source.execute(
                    "SELECT exercise_id FROM routine_exercises WHERE id=?", (identity,)
                ).fetchone()[0]
                basis = source.execute(
                    "SELECT weight_basis FROM exercise_defaults WHERE exercise_id=?",
                    (exercise,),
                ).fetchone()[0]
                if fields["weight_basis"] != basis:
                    allowed[(table, identity, "weight_basis")] = (
                        fields["weight_basis"],
                        basis,
                        "Previously approved permanent library Weight Basis migration",
                    )
    return allowed


def _write_manifest(path, selection):
    """Write a distinct private manifest and sync bytes before publication."""
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump(selection, handle)
        handle.flush()
        os.fsync(handle.fileno())


def _migrate_storage(value, target_version=2):
    """Upgrade explicitly; keep original and failed candidates for inspection.

    Known schemas 1–15 may upgrade to supported targets through 16. A matching target
    invocation is a read-only no-op; downgrades and unknown versions are refused. The caller must stop external tools and
    workers not following our locking protocol before requesting maintenance.
    """
    with storage_lock(value, exclusive=True, nonblocking=True) as root:
        source = _inspect_unlocked(root)
        if target_version not in (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16) or source["schema_version"] > target_version:
            raise StorageError("Unsupported migration target; downgrade is not permitted.")
        if source["schema_version"] == target_version:
            return {"changed": False, "schema_version": target_version}
        original = source["database"]
        original_hash = _digest(original)
        active = root / "config" / "active.json"
        original_selection = json.loads(active.read_text())
        token = uuid4().hex
        candidate_name = f"schema-{target_version}-{source['storage_id']}-{token}.sqlite3"
        candidate = root / "data" / candidate_name
        pending = root / "config" / f"selection-{token}.pending"
        archive = root / "archives" / f"selection-before-{token}.json"
        switched = False
        report = None
        try:
            if target_version == 16:
                from . import migration_report, native_conversion, maintenance, operations
                report = migration_report.begin()
                report.update(source_schema=source["schema_version"], storage_id=source["storage_id"],
                              original=original.name, candidate=candidate_name, source_sha256=original_hash)
                report["checks"].append("Source identity, exact schema, integrity, ownership and audits")
                report["stage"] = "pre-update backup"
                backup = maintenance.backup_locked(root, operations.read_state(root), uuid4().hex)
                if backup["status"] != "verified":
                    raise StorageError("Pre-migration backup failed verification.")
                report.update(backup_id=backup["id"], backup_sha256=backup["sha256"])
                report["checks"].append("Pre-migration SQLite backup verified")
                report["stage"] = "candidate copy and historical upgrades"
                migration_report.publish(root, token, report, "preparing")
            with candidate.open("xb"):
                candidate.chmod(0o600)
            source_connection = sqlite3.connect(original.as_uri() + "?mode=ro", uri=True)
            target_connection = None
            try:
                target_connection = sqlite3.connect(candidate.as_uri() + "?mode=rw", uri=True)
                source_connection.backup(target_connection)
                from .configuration_protection import capture, verify
                protected = capture(source_connection)
                if report is not None:
                    report["source_counts"] = native_conversion.counts(source_connection)
                if target_version == 2:
                    _upgrade_candidate(target_connection)
                else:
                    # First verify the released 1–15 path, including all old cell
                    # comparisons, before projecting any authorized schema-16 changes.
                    _upgrade_candidate(target_connection, min(15, target_version))
                # The old permanent-basis migration has one previously approved
                # semantic change. Declare each exact routine transition, not a
                # blanket exemption that could conceal unrelated settings resets.
                allowed = authorized_configuration_changes(source_connection, target_version, protected)
                verify(protected, capture(target_connection), allowed)
                if source['schema_version']<14 and target_version>=14:
                    for name in ('ego_lifts','ego_lift_audit','workout_set_checks'):
                        if target_connection.execute(f'SELECT count(*) FROM {name}').fetchone()[0]:
                            raise StorageError('Migration created unexpected Ego Lifts or draft checks.')
                # Compare every pre-existing table, row and NULL exactly. Counts
                # alone could miss a changed value or ownership relationship.
                existing = ["storage_metadata", "schema_migrations"]
                if source["schema_version"] >= 2:
                    existing += list(PHASE2_TABLES)
                if source["schema_version"] >= 3:
                    existing += list(WORKOUT_TABLES)
                if source["schema_version"] >= 4:
                    existing += list(HISTORY_TABLES)
                if source['schema_version'] >= 7:
                    existing.append('exercise_defaults')
                if source["schema_version"] >= 9:
                    existing += ["basis_transitions", "basis_assignments"]
                if source["schema_version"]>=11:
                    existing += ["exercise_icons", "exercise_weight_basis"]
                if source["schema_version"] >= 13:
                    existing += ['workout_sets', 'historical_sets', 'workout_weighin_prompts']
                    from .garmin import verify_rounding
                    verify_rounding(source_connection, target_connection)
                if source["schema_version"] >= 14:
                    # Schema 15 changes only new derived tables. Compare every old
                    # cell, including body weights, Ego attempts and their audits.
                    existing = [r[0] for r in source_connection.execute(
                        "SELECT name FROM sqlite_schema WHERE type='table' AND substr(name,1,7)!='sqlite_'")]
                for name in existing:
                    if source['schema_version'] < 14 and name in ('exercise_defaults','routine_exercises','exercises'):
                        # Configurations were compared semantically above, with
                        # every identity/value and declared allowance verified.
                        # Count rows too, including initially empty tables. Do
                        # not demand identical physical columns here: a future
                        # reviewed representation change can retain equivalent
                        # settings through capture's version-aware adapters.
                        if source_connection.execute(f'SELECT count(*) FROM {name}').fetchone()[0] != target_connection.execute(f'SELECT count(*) FROM {name}').fetchone()[0]:
                            raise StorageError('Migration changed protected configuration record counts.')
                        continue
                    # New metadata columns are allowed; every original column/cell
                    # must remain exactly identical, including NULL and audit JSON.
                    columns=','.join('"'+r[1]+'"' for r in source_connection.execute(f'PRAGMA table_info({name})'))
                    before = source_connection.execute(f"SELECT {columns} FROM {name} ORDER BY 1").fetchall()
                    after = target_connection.execute(f"SELECT {columns} FROM {name} ORDER BY 1").fetchall()
                    if name == "schema_migrations":
                        after = [row for row in after if row[0] <= source["schema_version"]]
                    if before != after:
                        raise StorageError("Migration changed pre-existing logical data.")
                if target_version>=9 and source['schema_version']<9:
                    for table in ('routine_exercises','exercise_defaults','workout_entries','historical_entries'):
                        if target_connection.execute(f"SELECT 1 FROM {table} WHERE weight_basis!='not_configured'").fetchone():
                            raise StorageError('Migration unexpectedly classified an exercise.')
                    for table in ('basis_transitions','basis_assignments'):
                        if target_connection.execute(f'SELECT 1 FROM {table}').fetchone():
                            raise StorageError('Migration unexpectedly created a conversion.')
                if target_version >= 10 and source['schema_version'] >= 9:
                    # Verify effective values too: immutable source cells alone
                    # would not detect applying a conversion overlay twice.
                    from .archive_history import all_completed
                    source_connection.row_factory=sqlite3.Row
                    target_connection.row_factory=sqlite3.Row
                    for person, in source_connection.execute('SELECT id FROM people'):
                        before_history=all_completed(source_connection,person, normalized=False)
                        after_history=all_completed(target_connection,person, normalized=False)
                        if len(before_history)!=len(after_history):
                            raise StorageError('Migration changed completed history.')
                        for (old_parent,old_rows),(new_parent,new_rows) in zip(before_history,after_history):
                            projected=[{key:row[key] for key in old} for old,row in zip(old_rows,new_rows)]
                            if old_parent!=new_parent or len(old_rows)!=len(new_rows) or old_rows!=projected:
                                raise StorageError('Migration changed effective historical values.')
                    source_connection.row_factory=None
                    target_connection.row_factory=None
                added = list(WORKOUT_TABLES) if source["schema_version"] < 3 and target_version >= 3 else []
                if source["schema_version"] < 4 and target_version >= 4:
                    added += [name for name in HISTORY_TABLES if name != 'workout_registry']
                    links = target_connection.execute("SELECT id,person_id,live_session_id,historical_session_id FROM workout_registry ORDER BY id").fetchall()
                    expected_links = target_connection.execute("SELECT id,person_id,id,NULL FROM workout_sessions WHERE status='completed' ORDER BY id").fetchall()
                    if links != expected_links:
                        raise StorageError("Completed-workout registry consistency failed.")
                if source["schema_version"] == 1:
                    added += list(PHASE2_TABLES)
                for name in added:
                    if target_connection.execute(f"SELECT count(*) FROM {name}").fetchone()[0] != 0:
                        raise StorageError("New tables are unexpectedly nonempty.")
                if report is not None:
                    report["checks"].append("Original cells and configuration through schema 15")
                    report["stage"] = "native projection"
                    projection = native_conversion.upgrade(target_connection, report)
                    report["checks"].append("Native data and configuration compared")
                    report["stage"] = "on-disk verification"
            finally:
                if target_connection is not None:
                    target_connection.close()
                source_connection.close()
            with candidate.open("rb") as handle:
                os.fsync(handle.fileno())
            _sync_directory(root / "data")
            selection = {"database": candidate_name, "storage_id": source["storage_id"]}
            # Reuse the exact startup validator against an isolated manifest view
            # without selecting the candidate for application connections yet.
            _validate_candidate(root, candidate, selection)
            # Validate prepared snapshots, chronology and every correction chain.
            from .maintenance import logical_check
            logical_check(candidate, target_version)
            if report is not None:
                with maintenance.connect(candidate) as verified:
                    native_conversion.verify_projection(verified, projection)
                    migration_report.results(report, native_conversion.counts(verified))
                report["checks"].append("On-disk values, exact DDL, integrity, foreign keys and audit chains")
                report["candidate_sha256"] = _digest(candidate)
                report["stage"] = "source preservation"
            if _digest(original) != original_hash or json.loads(active.read_text()) != original_selection:
                raise StorageError("Original storage changed during maintenance; activation refused.")
            # Session signing material is created only by explicit maintenance,
            # never by startup. Existing configured keys are never overwritten.
            key = root / "config" / "session.key"
            if not os.path.lexists(key):
                descriptor = os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(descriptor, "w") as handle:
                    handle.write(os.urandom(32).hex())
                    handle.flush()
                    os.fsync(handle.fileno())
            load_signing_key(root)
            if report is not None:
                report["checks"].append("Original file digest and active selection unchanged")
                report["stage"] = "durable activation"
                migration_report.publish(root, token, report, "validated")
            os.link(active, archive)
            _sync_directory(root / "archives")
            _write_manifest(pending, selection)
            _sync_directory(root / "config")
            os.replace(pending, active)
            switched = True
            _sync_directory(root / "config")
            if report is not None:
                migration_report.publish(root, token, report, "activated")
        except Exception as error:
            if switched:
                # Restore selection after a post-switch durability error. Both
                # database files and the archived original manifest stay intact.
                rollback = root / "config" / f"rollback-{token}.pending"
                try:
                    os.link(archive, rollback)
                    os.replace(rollback, active)
                    _sync_directory(root / "config")
                except OSError as rollback_error:
                    raise StorageError("Activation durability is uncertain; stop and inspect both preserved databases.") from rollback_error
            if report is not None:
                # No raw exception, payload or filesystem path belongs in a permanent report.
                report["discrepancies"].append(type(error).__name__ + " during " + report["stage"])
                report["selection_restored"] = switched
                report["source_unchanged"] = original.is_file() and _digest(original) == original_hash
                migration_report.publish(root, token, report, "failed")
            raise StorageError("Migration failed; original selection retained and candidate preserved for inspection. " + (str(error) if isinstance(error, StorageError) else "")) from error
        return {"changed": True, "schema_version": target_version}


def _validate_candidate(root, candidate, selection):
    """Validate full candidate using the same checks as startup, before switching.

    _inspect_unlocked accepts an explicit candidate selection only for this
    maintenance call. The public inspect_storage always reads active.json.
    """
    details = _inspect_unlocked(root, selection=selection)
    if details["schema_version"] not in (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16) or details["database"] != candidate:
        raise StorageError("Candidate schema validation failed.")


def migrate_storage(value, target_version=2):
    """Record meaningful explicit upgrade outcomes, but keep matching-version no-ops read-only."""
    # Read-only compatibility checks must retain their original no-write behavior.
    from .storage import inspect_storage
    from .diagnostics import emit
    try:
        compatible=inspect_storage(value)['schema_version']==target_version
    except StorageError as error:
        if target_version == 16:
            from . import migration_report
            with storage_lock(value, exclusive=True, nonblocking=True) as root:
                failure = migration_report.begin()
                failure["discrepancies"].append("Source validation refused before copying")
                if (root/"archives").is_dir() and not (root/"archives").is_symlink():
                    migration_report.publish(root, uuid4().hex, failure, "failed")
        emit(value,'ERROR','Database','Explicit migration refused unsafe source storage',error=error)
        raise
    if compatible:
        return _migrate_storage(value,target_version)
    emit(value,'INFO','Database','Explicit candidate migration requested')
    try:
        result=_migrate_storage(value,target_version)
    except Exception as error:
        emit(value,'ERROR','Database','Candidate migration failed; inspect retained sources',error=error)
        raise
    emit(value,'INFO','Database','Candidate migration completed; original database preserved')
    return result
