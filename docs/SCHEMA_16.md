# Workout Tracker 1.4.0 and schema 16

**SHAMELESSLY VIBE-CODED 🤖**

This application was built with a healthy dose of AI, questionable amounts of confidence, and minimal human supervision. It appears to work, but don’t mistake that for a warranty. Use at your own risk, and keep backups.

## Starting the services

The web worker and scheduler require schema 16. A web worker started against
an older supported database returns HTTP 503 for readiness and application
pages. The scheduler refuses to start. Neither service upgrades the database.
Use the independent updater to review and confirm the migration with both
writers stopped. Restart both services after verified activation. An older
worker cannot become ready by observing a changed selection.

## What is saved

An ordinary or manually entered workout has one workout_sessions identity and
one ordered list of workout_entries. Each entry has exactly target_sets ordered
workout_sets rows. A set has a status, optional repetitions and optional seconds.
One exercise weight in tenths of a pound applies to the whole entry. Zero is a
real measurement. A skipped set has NULL results. Drafts can contain partial
measurements and retain their navigation checkpoint and Done choices.

workout_date is the calendar date in the captured local time zone. occurred_at
is an instant or SQL NULL. Creation, start and finish timestamps keep their own
meanings. Preparing a past workout captures its prescription in an unfinished
session. Saving completes that same ID, so a retry cannot duplicate it or
replace a live draft. A confirmed correction updates current values and appends
a linked before/after revision in the same transaction. Verification checks
the original digest, every link and the last revision against current results.
The original prescription stays frozen.

The permanent Weight Basis belongs to exercise_defaults even when weight
tracking is disabled. Routine overrides and workout entries keep their own
snapshots. The capabilities mask identifies measurements. Weight Meaning,
measurement type, the exercise-level actual reps list, actual duration and
reps-required flag are retired. Only sets store actual seconds. The separate
historical tables, workout registry, normalization tables, basis lookup table
and weigh-in prompts are gone. Ego Lifts and body weights remain independent.

## Owner-approved conversion rules

- Preserve recorded reps, including zero. For earlier performed exercises that
  lacked actual reps, use the captured reps per set. Skip unrecorded weight
  exercises with NULL measurements.
- Copy a recorded exercise duration to each applicable completed set. A two-set
  plank with a 45-second target and a recorded minute becomes 60 and 60 seconds.
  Keep explicit individual corrections and original targets. If only set two
  was corrected to 35 seconds, the result is 60 and 35. A skipped set
  remains skipped with NULL seconds. Duration charts
  show the longest completed set per occurrence.
- Keep effective weights and their final basis. Audit checks verify earlier
  conversions without converting the saved weight again.
- Preserve incomplete drafts without assuming completion. Remove discarded
  sessions and unused historical preparations. Match each submitted form
  to its one actual workout. Keep the original IDs whenever possible and
  record mappings for collisions. The verification uses each database's
  actual associations and never assumes a particular household size.
- Preserve original snapshots, submitted preparations, old audit payloads,
  mappings and measurement provenance in migration_evidence. Its inventory
  covers the closed assignment and transition history too. The results shown
  in the app come directly from native entries and sets. A confirmed permanent
  exercise deletion projects retained evidence onto the surviving entries.

## Upgrade and recovery

Follow [the upgrade guide](UPGRADING.md). Protect a verified backup and an
offline copy of the entire storage tree, including private settings. Allow
space for the original, backups, candidate, temporary SQLite files and report.
Use the independent updater and explicitly confirm migration. Startup never
converts storage. Earlier releases upgrade through their frozen steps on an
isolated copy. The intermediate schema 15 must pass validation.

The conversion compares the plan to stored results and configuration, checks
actual disk cells, exact schema, associations, SQLite integrity, foreign keys
and audit chains, then rechecks the source digest and selection. Only a verified
candidate may replace the manifest. The original file and earlier selection
stay on disk. A verified pre-update backup is separate from the candidate.

The private report under `archives/migration-16-<token>.json` in external
storage includes checksums, identifiers, counts, inferred repetition indices,
mappings, case results, completed checks and outcome. Restrict access like a
backup. A failure may have only the information available at the failed stage.
An interrupted run can leave a preparing or validated report. Inspect the
active selection, check-storage and updater recovery records before retrying.
Never infer activation from a candidate filename.

If verification fails, keep the original, failed candidate, logs and report.
Investigate the discrepancy before attempting another explicit upgrade. If
activation succeeded but the service fails, use a compatible image and the
updater's recovery instructions. Never run an older incompatible application
against schema 16. Rehearse an older archive with its matching software and
storage identity in a separate tree, then explicitly upgrade that copy.
