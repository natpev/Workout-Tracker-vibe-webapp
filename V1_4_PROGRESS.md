# Workout Tracker v1.4.0 implementation checkpoint

**SHAMELESSLY VIBE-CODED 🤖**

This application was built with a healthy dose of AI, questionable amounts of confidence, and minimal human supervision. It appears to work, but don’t mistake that for a warranty. Use at your own risk, and keep backups.

## Resume here

Use the existing `release/1.4.0` branch from `d88b8c43a232146420518fe5f37a1fa59a303b64`.
Read AGENTS.md and the owner's approved v1.4.0 scope, then check local status, log,
diff and remote branches. Baseline release-info returned 1.3.0 / 15. Target is 1.4.0 / 16.
No application code has changed. No migration to 16, activation, release tag, merge
or deployment has taken place. No prior tags were advertised by origin.

**Stopped at source reconciliation under the owner's inconsistency rule.** Case 6
lists 224 snapshots for 30 submitted forms plus 14 snapshots for two unused forms.
Case 11 lists 210 historical entries for the same 30 workouts. In schema 15,
`history.complete_historical` saves one entry for each snapshot, even for a skip.
`maintenance.logical_check_connection` requires exact per-form correspondence
including order and prescription. Permanent exercise deletion projects the form
and entries together. A gap of 14 submitted snapshots would fail source validation.
The named December 23 backup is absent from the workspace and chat attachments.
No personal data was inspected. The numerical discrepancy is in the brief.
There is no evidence of damage to the owner's database.

Next step is to confirm whether 224 counts **all** snapshots (210 submitted
plus 14 unused). If the approved backup becomes available, only use a disposable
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
| 1 | Completed legacy entries to native sets with recorded zero and internal prescription provenance | Pending |
| 2 | Recorded legacy duration on each applicable set with separate targets | Pending |
| 3 | No recorded weight means skipped legacy weight sets with NULL actuals | Pending |
| 4 | Remove discarded sessions and associations only | Pending |
| 5 | Convert defaults and routine overrides to capabilities with exact semantic comparison | Pending |
| 6 | Submitted form evidence and verified unused-form deletion | Blocked on submitted snapshot count |
| 7 | Native correction revisions, effective values and original evidence | Pending |
| 8 | Materialize effective basis and corrected weights exactly once, retain assignments | Pending |
| 9 | Drop Weight Meaning columns and active usage including Ego | Pending |
| 10 | Replace normalized sidecars with native sets | Pending |
| 11 | Merge manual and live workouts exactly once with verified mappings | Blocked on case 6 |
| 12 | Preserve resumable draft, partial results, NULLs and navigation | Pending |
| 13 | Retire stored forms and preserve atomic manual entry and retries | Pending |
| 14 | Repoint registry references and remove registry | Pending |
| 15 | Remove exercise-level reps, duration and requirement fields | Pending |
| 16 | Remove measurement type from active storage and use capabilities throughout | Pending |
| 17 | Required local workout date and nullable occurrence, preserve other timestamps | Pending |
| 18 | Permanent basis in defaults including disabled Weight | Pending |
| 19 | Remove runtime compatibility paths, retain explicit upgrade tooling | Pending |
| 20 | Candidate verification and permanent report including failures | Source invariant reproduced, implementation pending |
| 21 | Remove prompt, nonblocking Garmin with shared 12-hour attempt gate, dated summary weight | Pending |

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
evidence only. None of the actual snapshot counts has been verified.

Baseline v1.3.0 backend on the fetched main source passed all 903 tests in
203.72 seconds. Used the workflow backend command with the pinned environment.
Browser and Docker tests have not been run for this checkpoint. No v1.4.0
test result or production verification is claimed.
