# Workout Tracker v1.4.0 implementation checkpoint

**SHAMELESSLY VIBE-CODED 🤖**

This application was built with a healthy dose of AI, questionable amounts of confidence, and minimal human supervision. It appears to work, but don’t mistake that for a warranty. Use at your own risk, and keep backups.

## Resume here

Use the existing `release/1.4.0` branch from `d88b8c43a232146420518fe5f37a1fa59a303b64`.
Read AGENTS.md and the owner's approved v1.4.0 scope, then check local status, log,
diff and remote branches. Baseline release-info returned 1.3.0 / 15. Target is 1.4.0 / 16.
Work is on the feature branch only. The feature branch advertises 1.4.0 / 16 for testing only. No prior tags were advertised by origin.

**Owner clarification approved.** Case 6 covers 32 forms with 224 total snapshots.
The 30 submitted forms have 210 snapshots matching the 210 historical entries
in case 11. Preserve those relationships once and remove only the two unused
forms with 14 snapshots. The owner independently verified the backup, including
per-form counts, integrity and foreign keys. The backup is unavailable here.
These are reference totals for fixtures only. Validate every source independently.

If the approved backup becomes available, only use a disposable
copy and verify the complete source first. Run this read-only count query against
the copy. Keep all personal data, backups and permanent migration reports outside Git.

```sql
WITH counts AS (
    SELECT w.id IS NOT NULL AS submitted,
           json_array_length(f.snapshots_json) AS snapshots,
           (SELECT count(*) FROM historical_entries e
             WHERE e.session_id=w.id AND e.person_id=w.person_id) AS linked
      FROM historical_forms f LEFT JOIN historical_workouts w
        ON w.form_id=f.id AND w.person_id=f.person_id
)
SELECT submitted, count(*) AS forms, sum(snapshots), sum(linked),
       sum(submitted AND snapshots != linked) AS mismatched_forms
  FROM counts GROUP BY submitted;
```

Do not hardcode totals, treat unmatched submitted snapshots as unused, create
extra completed workouts, drop unexplained rows or relax the source check.
Once reconciled, write source inventory and refusal tests before implementing
the candidate conversion. Inventory the old cells, owner relationships and
audit chains and verify every permitted change against the candidate.
Validate both fresh and earlier upgrade paths. Preserve the explicit confirmation,
verified backup, original bytes, locked candidate verification and safe activation.
The independent updater already reads the release target and verifies backups.
Ensure standalone migration also has a verified backup and a durable failure report.

## Approved scope

| Case | Requirement | Status |
| --- | --- | --- |
| 1 | Completed legacy entries to native sets with recorded zero and internal prescription provenance | Implemented, synthetic checks passed before final service cleanup |
| 2 | Recorded legacy duration on each applicable set with separate targets | Implemented, synthetic checks passed before final service cleanup |
| 3 | No recorded weight means skipped legacy weight sets with NULL actuals | Implemented, synthetic checks passed before final service cleanup |
| 4 | Remove discarded sessions and associations only | Implemented, synthetic checks passed before final service cleanup |
| 5 | Convert defaults and routine overrides to capabilities with exact semantic comparison | Implemented, synthetic checks passed before final service cleanup |
| 6 | Submitted form evidence and verified unused-form deletion | Implemented, synthetic checks passed before final service cleanup |
| 7 | Native correction revisions, effective values and original evidence | Implemented, synthetic checks passed before final service cleanup |
| 8 | Materialize effective basis and corrected weights exactly once, retain assignments | Implemented, synthetic checks passed before final service cleanup |
| 9 | Drop Weight Meaning columns and active usage including Ego | Implemented, synthetic checks passed before final service cleanup |
| 10 | Replace normalized sidecars with native sets | Implemented, synthetic checks passed before final service cleanup |
| 11 | Merge manual and live workouts exactly once with verified mappings | Implemented, synthetic checks passed before final service cleanup |
| 12 | Preserve resumable draft, partial results, NULLs and navigation | Implemented, synthetic checks passed before final service cleanup |
| 13 | Retire stored forms and preserve atomic manual entry and retries | Implemented, synthetic checks passed before final service cleanup |
| 14 | Repoint registry references and remove registry | Implemented, synthetic checks passed before final service cleanup |
| 15 | Remove exercise-level reps, duration and requirement fields | Implemented, synthetic checks passed before final service cleanup |
| 16 | Remove measurement type from active storage and use capabilities throughout | Implemented, synthetic checks passed before final service cleanup |
| 17 | Required local workout date and nullable occurrence, preserve other timestamps | Implemented, synthetic checks passed before final service cleanup |
| 18 | Permanent basis in defaults including disabled Weight | Implemented, synthetic checks passed before final service cleanup |
| 19 | Remove runtime compatibility paths, retain explicit upgrade tooling | Native services in place, full CI rerun pending |
| 20 | Candidate verification and permanent report including failures | Implemented, synthetic checks passed before final service cleanup |
| 21 | Remove prompt, nonblocking Garmin with shared 12-hour attempt gate, dated summary weight | Implemented, synthetic gate, overlap and summary checks passed |

## Affected areas and outstanding checks

- Storage, migrations, configuration protection, maintenance, CLI, readiness,
  deletion review, old schema readers, updater, restore and downloads.
- Catalog, defaults, routine editing/copy, measurement validation, live snapshots,
  draft navigation, manual entry, corrections, history index, listing, statistics,
  charts, CSV, reports, Ego, templates, editor and autosave scripts.
- Workout start and completion views, Garmin claims, scheduler and body-weight queries.
- Run full backend, Chromium mobile/desktop, Docker Compose, real image,
  migration/failure, backup/restore, upgrade and recovery suites on final source.
  Retain release tests and add schema-16 coverage. Use only mock Garmin calls.
- Update README, AGENTS, PROJECT_SPEC, release notes, storage, measurements,
  upgrade, deployment, Garmin and testing guides. Include the permanent nine-step
  owner approval policy. Review commands, links, metadata, diff and all release
  gates before direct main merge, push, tag and verification. Remove this temporary
  file before release. No PR, force push or home deployment.

## Verification to date

Disposable schema-15 rehearsal with 32 seven-exercise forms, 30 submitted,
including skipped exercises and explicit zero, passed full source validation.
The two unused forms accounted for 14 of the 224 total snapshots. Adding one
extra snapshot to each of 14 submitted forms in an isolated in-memory copy
produced 224 submitted snapshots against 210 entries. SQLite integrity and
foreign keys passed, but full logical verification rejected the mismatch with
“Historical prescriptions differ from their preparation.” This is synthetic
evidence only. The owner supplied the actual counts separately.

Baseline v1.3.0 backend on the fetched main source passed all 903 tests in
203.72 seconds. Used the workflow backend command with the pinned environment.
Browser and Docker tests have not been run for this checkpoint. No v1.4.0
test result or production verification is claimed.

Case 21 runtime implemented. Removed prompt and added person/day lookup in
completed and historical summaries. Web workers launch a daemon thread only
after committing a new workout missing today's weight. Recheck generation,
local day, shared claim and 12-hour attempt history inside the exclusive lock.
Existing sync handles bounded network, retry and cleanup. Credential verification
no longer counts as sync. Existing private files conservatively retain their
old last_attempt. The prompt table will retire with schema 16.
Garmin/body/start tests passed 124 cases after fixing the concurrency test's
mock return value. Browser, Docker and full regression runs remain outstanding.
Next implement schema 16 conversion and validation on isolated copies.

Candidate checkpoint. Four new synthetic migration tests passed. They cover
the corrected 32-form example, preservation of 210 entries and skips/zero,
backup/restore, legacy 2 × 60 seconds, explicit 12/10/0, 14 archived basis
assignments, 15 correction records and rejection of a changed target. The
original schema is fully compared through 15 before projecting native cells.
The verified backup and private archives/migration-16-*.json report are saved
in disposable storage. Additional fault, audit, draft and deletion tests remain.
Do not expose the CLI target until the new runtime, removal of old paths,
metadata, regression and release checks are ready. Next wire native readers,
writes, correction and catalog services. No actual backup was available.

Native service checkpoint. Cases 1–6, 10–18 now have candidate and service
paths, with release checks outstanding. Cases 7–9 include native corrections,
Ego and mixed-workout deletion. Strengthen independent evidence checks next.
Case 19 is transitional. Archive and schema 16 paths currently coexist in
services. Retire obsolete web/worker paths before publishing 1.4.0. Case 20
now also has a fresh synthetic inventory matching the approved 233 old results,
19 durations including five two-set minutes, nine skipped weight entries,
13 discarded sessions with 101 entries, 19 defaults, 28 overrides, corrected
Case 6 inventory, 36 completed sessions and one 8-entry, 22-set draft. Migration
and subsequent resume/finish passed with original bytes unchanged. This is
not the owner's backup. The basis fixture is separate from that inventory.

Passed 68 configuration, workout, deletion and candidate checks, then the
additional scale rehearsal. Chromium passed 4 upgraded-history/layout tests
and 16 schema-16 release workflows. The expanded backend run exposed tests
using old table names or passing 13 to validation on schema 16. Updated those
tests to check the active storage model. The earlier high-precision Garmin
import fixture specifically needs schema 13. Its file passed all 65 tests.
Rerun the full suite on final code. GitHub checks for d0626d9 passed all
three branch jobs. Release metadata, full Docker, docs and final gates pending.

Case 20 verification checkpoint. The independent source comparison uses the
persisted schema-15 results, draft NULLs, original dates, per-form snapshot
lengths and revision associations before rebuilding anything. A second pass
compares actual disk cells against the plan. Full verification now binds the
evidence inventory, closed basis transitions and assignments, checks ordered
effects against original IDs, and verifies the final materialized basis.
Deletion of a reviewed exercise and discard of a migrated draft reconcile the
inventory under the existing capability. Failure reports name the stage and
whether the manifest needed rollback, without serializing exceptions.
11 synthetic migration tests passed, including projection faults, changed DDL,
lost evidence, failed final report publication, retry and mixed Ego deletion.
The initial expanded backend run finished with 985 passes and the eight known
old-schema test failures discussed above. Await a full run after their fixes.
Next verify collision/partial draft cases and retire runtime compatibility.

Release-candidate metadata checkpoint. The schema 16 target is now available
by explicit CLI confirmation on the branch. This does not authorize release,
server changes or merge. Updated the README, project policy, operator guides,
technical references and user-facing release notes. Documentation tests passed
3/3, local image built, Compose config validated, and full local backend,
Chromium and Docker rehearsals launched. CI backend and Docker smoke passed on
2054ac8, before the independent verifier. Full verification remains outstanding.
Next complete Case 19 isolation, ensure summary/export fields match native
semantics and reconcile the outstanding regression results before release.

Native reporting checkpoint. Reports, their detail export, peak duration and
Ego personal records now use current sets and permanent basis. Paged history
uses five SELECTs including owner validation regardless of page length. Added
a query trace test for page order, direct reads and no audit replay. Rehearsed
ID collisions and a partially entered draft across conversion. All 88 focused
tests in test_native_conversion, test_reports, test_history_release120,
test_release130 and test_release110 passed together. CI lint passed locally.
Backend and Docker smoke passed on GitHub for b93096d, Chromium pending.
The simultaneous local suite run yielded 979 backend passes and 20 updater
failures with insufficient disk for the updater reserve. Docker rehearsals
also need a dedicated rerun. Keep the real free-space check and run suites
separately with their own temporary directories. Next retire remaining old
presentation and service logic (Case 19), then verify the final release gates.

Updater and Garmin follow-up. Reclaimed space from disposable test builds.
All 20 affected backend tests passed on a separate rerun without changing
the free-space floor. The first local Docker run stopped with 17 passes, 10
failures and 10 errors under disk exhaustion. Require full container testing
on release/* pushes before merge. A new concurrent CSRF POST test passed on
13 and 16. Both requests returned the same draft while one simulated Garmin
request remained blocked. The previous weight row survived byte-for-byte
at the SQL value level. Next recheck the migrated browser fixtures and Docker.

Verified GitHub run 51445595022 for f40f10b. Logs show 1,002 backend,
185 Chromium and all 37 Docker tests passed. The earlier local Chromium
run also completed with 185 passes, plus a separate 39-pass run for Garmin
and migrated Chromium tests. The earlier local Docker disk failures remain
documented above. The owner backup is still unavailable in this workspace.

Case 19 in progress. Extracted the old source/audit readers for explicit
migration, configuration comparison and backup validation. The new reader
continues to access native sets directly. 79 local tests passed across native
conversion, schema 15 history, combined measurements and chronology. The
older web pathways and old-schema fixtures still need further separation.
Next independently compare source ledger payloads and non-workout records.

Independent migration verification checkpoint. All 16 conversion tests pass.
A separate synthetic source contains 225 assignment events linked to 225
corrections and seven later ordinary revisions (232 revisions total). The
converted readings were 20 lb after the single archived 40 → 20 lb conversion
or 22.5 lb after a later correction. Verified 225 distinct workouts, ownership,
external source bytes and post-activation full validation. This is independent
of the 36-session fixture and does not describe an inspection of owner data.
The pre-rebuild comparison now independently checks copied tables, Ego,
original forms, evidence, basis links, draft checkboxes and provenance, with
negative tests for a changed routine and internally rehashed incorrect evidence.
Next port resumed timed draft UI coverage to native set inputs.

Timed drafts checkpoint. Migrate the retained schema 11 draft all the way to
16 before testing it in Chromium. Use the same pairwise typing protection
for each set. Autosave acknowledges minute/second pairs by set index and
normalizes only the acknowledged raw values after leaving both controls.
Removed sidecar audit reconstruction from the detail page. 135 focused tests
passed including cursor preservation, delayed successes, rejected input,
navigation and reload, native conversion, release 1.1 and 1.3 fixtures.

Docker rehearsal change. Build the previous deployed application from the
pinned 1.3.0 Git tree in the test environment. Older storage now starts the
previous image before the actual host v4 test builds the candidate. Check the
recovery image version and validate migrated report counts. A schema 16 code
update still uses the current image. Verify this change on the full CI runner.

Native export checkpoint. Removed the old exercise-level CSV writers, meaning
labels, extra duration column and schema dispatch. Exports now use capabilities,
permanent identity, basis, occurrence, actual sets and statuses. Ported shared
Library, historical form, linked errors, correction conflicts, filters and
combined exercise browser fixtures. Migrated the Docker export scenarios
through classified schema 9 to 16 without relaxing the unclassified-source
refusal. The full Docker run on 1a717c1 passed including the actual prior-image
rehearsal. The updated export probes still need their own CI run.

Local results include 157 backend tests, 55 Library and UI checks and
12 focused browser scenarios. These groups overlap. A previous concurrent
pytest run removed another run's temporary directories. Reruns use distinct
temporary roots. Next migrate workout navigation and active input tests, then
retire obsolete chart and input branches. No approved backup found here.

Cases 2, 7 and 12. The schema 15 chart-wide duration preference could leave
a target on an untouched set after a different set was edited. Project each
set by its source instead. A recorded minute and one correction to 35 seconds
become 60, 35. Explicit skips remain NULL. Check original bytes, before/after
audit values, chart maximum and the independent candidate comparison. All
19 native conversion tests plus eight workout and progress Chromium tests
passed. Native repeated-hour and typing checks passed six focused scenarios.
Discard confirmation now also checks all three tables have no draft rows.
Next separate old Ego Lift fixture generation from production writes.

Ego and integrity checks. Removed the old Ego write column and old Progress
filter source table. Native attempts now have fixed SQL, and audit checks
compare all immutable fields, including archived evidence. The old-format
migration fixture writes the specific synthetic source row in tests only.
Moved automatic entry, stale review, corruption, paging and Ego regression
tests to schema 16. Verify one bulk load for a page and no registry queries.
122 focused tests passed. Next move the remaining manual entry/browser
fixtures to native sets and recheck Docker and CI before any release.

Schema 16 HTTP and browser checkpoint. Replaced schema 2–10 browser data
with current sets or classified migration sources. Tests now cover the actual
shared Library rename behavior, permanent deletion review, explicit manual
set status, correction, mobile typing, draft NULLs, person switching and
backup retention including the migration backup. The old visual comparison
uses a test-only condition for the old template on the known weight fixture.
A 390 × 844 viewport exposed controls below the fold. Live repetition fields
now share a responsive grid, and timed fields retain linked labels in order.
The original viewport/contrast test passed on rerun. 47 focused HTTP checks
and 22 basis and history browser tests passed. The LAN suite requires short
temporary paths for Unix sockets. The first run exceeded that path limit.
Local retries with a short --basetemp passed those five tests.

The 1a717c1 CI run 51489680236 passed all three jobs. Docker and backend
also passed for 48751b4. Its Chromium job still uses old routine and menu
fixtures against the new schema 16 Progress fixture. The current branch
moves these fixtures together. Check all jobs again before release. Next
retire the remaining pre-16 form, display and service dependencies. No merge.

### Native HTTP, forms and readiness checkpoint

GitHub run 51492901139 on 9419b4f passed 1,009 backend, 185 Chromium
and 37 Docker checks. The following changes need their own CI run.

Case 19 in progress. Web workers and the scheduler now require schema 16.
A pre-upgrade worker refuses requests before CSRF handling and still
refuses after a manifest switch. Operators explicitly upgrade and restart.
Removed obsolete template, JavaScript, autosave and historical form branches.
The defaults editor uses native configurations for previews and both scopes.
Updated container and HTTP fixtures and tested the last released database
remaining byte-identical on refusal. Fixed invalid configuration redisplay
when duration fields are absent. 189 local service, defaults, scheduler,
request, workout and management checks passed. A larger run exhausted the
updater disk reserve and reported 38 failures, all in updater scenarios.
Rerun after clearing disposable pytest output. Continue with native chart,
catalog, workout, history and deletion services and older fixture builders.
No merge or production access.

### Native Progress and previous-performance checkpoint

After cleanup all 87 updater and related checks passed locally with the
disk guard enabled. Run 51960597684 for 7a50ce3 passed backend (996) and
Docker (37). The new fixture below restores the two installation paths
for tests that previously served schemas 13 and 16 directly.

Case 19 in progress. Removed old live/manual union and correction replay
from pagination, chart labels, empty chart choices, previous-performance
lookup, display helpers, routine ordering and lifting totals. Previous lookup
selects at most two workouts for full loading across any number of skips.
Body weight and Garmin HTTP checks now run against both a direct install
and an explicit schema 13 upgrade. Added a pre-conversion lifting oracle
in tests and compare the native result after migration. The schema 3 timer
test explicitly configures its independent schema 7 preset before upgrading
to avoid guessing a basis. The original migration guard rejected the
unconfigured synthetic preset as expected.

Local overlapping checks passed for 212 history/workout cases, 202 lifting
and legacy migration cases, and the two targeted archive order tests after
fixing the fixture. Continue removing pre-16 writes and service branches
while retaining explicit older candidate verification and source fixtures.
Check CI for this checkpoint before release. No merge or deployment.

### Native deletion checkpoint

Case 19. Deleted pre-16 destructive service branches and obsolete table
fingerprints. Explicit deletion checks the current schema and the same
typed, acknowledged, revision-bound review. Mixed sessions and audits are
projected by the native deletion service. Earlier backups are separately
restored and upgraded before testing current deletion. 309 focused tests
passed, with two updater cases outside this run. Next isolate the remaining
pre-16 write fixtures from the shipped history, workout and catalog APIs.

### Native history and live entry checkpoint

Case 19. The application now reads and writes native sessions and sets through
the history and workout services. Synthetic old-image writers moved to
tests/archive_inputs, which is excluded from the app image. Conversion and
archive verification use the real migration readers. Tests that cross the
upgrade switch call the current service on schema 16. The broader run
exposed six fixture setup failures. After fixing their old-schema seeding
and collision injection, all 79 tests in the affected suites passed. Next
separate the old configuration fixtures and run all three CI jobs again.

### Capability-only services and CI correction

Case 19. The current catalog uses capabilities and permanent defaults.
Pre-16 record builders now live only in tests/archive_inputs. Archive
configuration and historical audit readers still validate backup and
candidate sources. Live Finish reads Done indices once per weight-only
exercise. Artwork queries expect the verified current schema.

A preliminary backend run passed 958 checks with one schema 7 fixture
calling the current writer. That test now passes after fixing the fixture.
The Chromium job on 7a50ce3 failed 16 cases and passed 169. The failures
used schema 13 with a schema 16 worker. The shared browser setup now runs
the candidate migration after seeding, retaining both fixture variants.
Two earlier draft setups also use the old test-only writer before upgrade.
Recheck full branch CI and review release documents and migration evidence
before removing this checkpoint. No main merge or deployment yet.

### Release verification checkpoint

All cases implemented. Three independent generated rehearsals activated
without warnings or discrepancies. See docs/TESTING.md for measured counts.
The actual backup remains unavailable. Local backend runs passed 48 updater
tests, 962 other tests and the new independent repetition-mode test. A
focused run of browser and schema 7 tests passed 73 checks. CI 51963296147
passed the 1,010 backend tests before the additional test. Rechecked release
metadata, README, update confirmation, documentation links and upstream
main at d88b8c4. Wait for full CI, resolve any failures, remove this file,
verify the final diff, then fast-forward and tag only after green checks.
