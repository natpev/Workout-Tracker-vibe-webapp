# Working on Workout Tracker

**SHAMELESSLY VIBE-CODED 🤖**

This application was built with a healthy dose of AI, questionable amounts of confidence, and minimal human supervision. It appears to work, but don’t mistake that for a warranty. Use at your own risk, and keep backups.

## Current release and scope

Version 1.4.0 targets schema 16. The user authorizes implementation, verification
and direct main merging for this release, without a pull request or PR API attempt.
Never deploy, access production workout data, force-push, bypass protections,
discard unrelated work or investigate the excluded duplicate/orphaned-history issue.
Read PROJECT_SPEC.md, README.md and maintained docs before changing application code.
Keep earlier migration definitions and archive validators for explicit upgrades
and maintenance. Seed old formats with tests/archive_inputs. Never include those
writers in the application image. Current web and scheduler workers require
schema 16.

## PERMANENT — never reset user-configured exercise settings

Updates, migrations, maintenance, imports and general application changes MUST NOT
silently replace existing Exercise Library defaults or anyone's routine settings.
Preserve the database's CURRENT sets, reps, duration, capabilities, Weight Basis,
meaning, notes and every other configuration field. A stored 2 × 15 stays 2 × 15;
never substitute generic 3 × 12. Never guess or reconstruct previously altered
settings. New exercises may use initial defaults. Explicit user edits and confirmed
Apply-to-My-Routines remain allowed and person-scoped.

Every candidate migration MUST capture and compare semantic configurations using
configuration_protection.capture/verify before activation. Schema representation
changes must map equivalent meanings. A deliberately authorized change must name
the exact identity, field, old/new values and reason and validate that exact result;
no blanket exemptions. Unexpected changes reject activation and retain the original
database, selection and existing backups. Keep regression tests with varied library
and independently customized per-person routines, including a simulated reset that
must fail. This requirement applies to every future release.

## Architecture and documentation

Use Flask, SQLite, responsive HTML/CSS and small local JavaScript modules. Keep
business validation in shared Python services, not duplicated across seven capability
combinations. Every new workout uses one exercise-level weight and independent
set rows for enabled reps/duration/status. Old formats belong only in offline migration and audit checks. See docs/MEASUREMENTS.md.

Comment every source file using valid language syntax. Header disclosure:
SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
Explain purpose, callers, data reads/writes and significant functions/data flows
in beginner-friendly comments. Explain nonobvious safety/error handling; avoid
line-by-line noise. Do not put comments in JSON. Preserve the full humorous
disclosure in documentation; never add a repeated visible application banner.

Keep components understandable: catalog/routines, measurements/workouts, history,
statistics, body weight, Garmin, reports, storage/maintenance, updater and frontend.
Avoid speculative rewrites and unnecessary abstraction. Preserve accessible
mobile navigation, one exercise per screen, themes, accent colors and local assets.

## Permanent data guarantees

- No initialization, migration, restoration, replacement or repair at ordinary
  startup. Missing/damaged/incompatible storage must fail safely.
- Migration uses a separate copied candidate and explicit consent. Verify exact
  DDL, every old cell/NULL, integrity, foreign keys and logical audit consistency
  before atomic selection. Preserve originals and failed candidates for recovery.
- Completed prescriptions stay immutable. Only a confirmed, revision-checked
  correction may update active results and append its audit atomically.
- Preserve prior Weight Basis conversions/classification audits exactly once.
  Never restore old conversion writers. Assigned exercise basis remains permanent,
  including when weight tracking is disabled. No name-based identity merging.
- SQL NULL is unknown/unrecorded/skipped, never implicit zero. Explicit set status
  distinguishes incomplete/completed/skipped. The live UI infers completion from
  measurements and skips untouched blanks only on Finish; weight-only sets use Done. Zero weight/reps are valid; duration
  is positive. Only explicit conversion of pre-set history may use the explicitly approved legacy prescription assumptions. Preserve source measurements and provenance. Never apply assumptions to modern skipped or unknown sets.
- Each person's routines/drafts/results/body weights/Garmin remain independent.
  Exercise definitions/IDs/defaults are shared. Copy only settings, never history.
- Defaults Only never changes routines/history. Confirmed Apply changes only the
  selected person's configurations, atomically; started drafts remain snapshots.
- All writes use existing root/database locks, owner checks, transactions, CSRF,
  revision checks and signed previews where required. Protect stale requests.
- Workout progress follows acknowledged Next navigation, never populated fields.
  Autosave must not replace focused inputs, alter their text or steal focus.
- Backups and restores preserve exact schema/identity and candidate validation.
  Never silently downgrade, restore after an update, or restart an incompatible
  old image after a new schema has been activated.
- Database downloads use SQLite backup, verify the snapshot and remove temporary
  paths. They exclude Garmin secrets and are not whole-tree backups.
- Secrets stay in private external files, mode 0600, never SQL, exports, diagnostics
  or response payloads. Garmin uses verified official endpoints, bounded HTTPS,
  no redirects, per-person credentials, idempotent source identities and safe retry.
  Keep remote requests outside workout/storage transactions.
  Garmin wire units and timestamps require explicit validation; do not infer units
  from magnitude or silently reinterpret legacy units. Round Garmin imports once
  to tenths with ROUND_HALF_UP; prior precision changes require preserved audits. Clear owned claims on
  unexpected errors/cancellation; preserve bounded recovery for killed workers.
- Passwordless trusted-LAN operation stays explicit. Do not introduce accounts,
  passwords or HTTPS requirements. LAN users can access/manage household data.

## Maintenance checks

Preserve the separation between bounded ordinary-session checks and full
storage verification described in docs/STORAGE.md. Never use a prior successful
integrity scan to authorize a write. Keep generation checks under the root lock,
including after slow Garmin calls. Keep deletion fingerprints current whenever
new exercise or historical state is added.

Use tools/performance.py with temporary synthetic data only. See docs/PERFORMANCE.md
for comparable datasets and profiling instructions. Verify filter ownership and
cross-page records, stale autosave responses and focused controls. Rerun staged
installer failure and rollback checks when changing the independent host service.

## Testing and release workflow

Use disposable synthetic storage for all tests, including failure/destructive
scenarios. Never real workout data or actual Garmin credentials. Use official API
response mocks. Run backend, Chromium/mobile, migration/backup/updater and available
Docker suites. Do not weaken/remove tests to make a release pass. Fix defects and
add regression coverage. Document actual limits; do not claim physical Safari,
hardware installation or real Garmin-account testing without performing it.

Review full diff, fetch latest main, reconcile safely and rerun affected tests.
Only merge when blocking tests pass. Push feature branch, fast-forward main where
possible, push/fetch and verify remote ancestry/SHA, then delete only the fully
merged feature branch. No PR or PR API request is permitted in this task.

## PERMANENT — interruption-safe implementation and resumption

Assume substantial development tasks may span multiple usage allowance cycles,
context resets or Codex sessions. Do not rush changes or lower verification
standards merely to try to finish within one usage cycle.

- For substantial tasks, maintain a temporary progress document on the existing
  feature branch from the start. Cover the approved scope and status of each
  requirement, important implementation decisions, completed tests and actual
  results, outstanding tests, known issues, remaining work and the next concrete
  step. Record enough repository and migration state to resume safely.
- Update the progress document at logical checkpoints throughout development,
  not only when nearing a usage limit. Make small, coherent checkpoint commits
  of the work and updated progress document. Push the feature branch at safe
  checkpoints so progress can survive a workspace reset. Do not commit personal
  data, database backups, credentials, secrets or unrelated workspace changes.
- After interruption, resume on the existing feature branch. Read AGENTS.md,
  the approved scope and the progress document; inspect Git status, commits,
  diffs and remote state; verify prior results as necessary before continuing.
  Preserve unfinished work and do not start a duplicate implementation.
- Never treat an interrupted task, checkpoint commit or passing subset of tests
  as a completed release. Do not merge to main, activate a database migration or
  deploy prematurely. Keep all existing approval, verification and release
  safeguards; resume outstanding tests and resolve release-blocking defects.
- Before the final release, transfer durable decisions and required verification
  evidence into maintained documentation and the release report, remove the
  temporary progress document, and verify the final diff and release normally.

## PERMANENT mandatory checks — every future release

Before merging any major, minor or patch release, bug fix, UI, database or deployment
change, Codex MUST:

1. Open and review README.md against actual features.
2. Verify installation commands, settings and upgrade/recovery instructions against
   the real repository; update anything that changed.
3. Check versions, links and referenced filenames.
4. Preserve the friendly opening, near-top Installation — Start Here guide and full
   SHAMELESSLY VIBE-CODED disclosure.
5. Include accurate concise human-readable release notes in releases/VERSION.json
   in the approved source. Match the version; no raw commit logs, hashes, internal
   filenames, schema jargon or invented features.
6. Verify release notes and record README/command/link review in the release report.
   If no README edit is needed, explicitly report that review confirmed accuracy.

These requirements are mandatory, not optional. Keep maintained docs current
rather than adding a new obsolete phase checklist for every small patch.

Ego Lifts uses a routine-style Start Ego Lift tile, a dedicated dropdown selection
screen with shared artwork/latest five attempts, and a separate recording screen.
Ego History is the third History / Progress tab. Read docs/SCHEMA_16.md before touching native history or the conversion ledger.

## PERMANENT database change policy

1. Inspect existing records on an authorized disposable copy before designing changes.
2. Identify every affected format and conversion case.
3. Present each case individually to the project owner.
4. Obtain explicit approval for each case before creating an implementation prompt.
5. Convert affected records to the approved canonical model on a distinct candidate.
6. Preserve meaningful originals and audit evidence.
7. Verify the entire candidate, including data values and ownership.
8. Refuse activation if any required verification fails.
9. Retire obsolete active structures and runtime compatibility paths after verified conversion.

Never use permanent runtime compatibility layers to avoid an approved migration.
