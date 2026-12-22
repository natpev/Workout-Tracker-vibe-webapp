# Schema 15 and normalized historical measurements

**SHAMELESSLY VIBE-CODED 🤖**

This application was built with a healthy dose of AI, questionable amounts of confidence, and minimal human supervision. It appears to work, but don’t mistake that for a warranty. Use at your own risk, and keep backups.

## Explicitly approved interpretation

The user approved these assumptions for legacy records only. An exercise with a
recorded weight (including zero) or duration is performed. Its prescribed sets
are completed. Recorded reps take precedence, including explicit zero. Otherwise
each performed set uses the captured target reps. Each performed timed set uses
its captured target duration. No measurements means skipped derived sets with
NULL actual values. No modern set or routine configuration uses these assumptions.

An original exercise-level duration is retained separately. For example,
two prescribed 45-second sets with a recorded overall result of 60 seconds retain
both 45-second set values and the distinct genuine 60-second result. Neither
set is represented as a measured 60 seconds. Progress uses the genuine overall
60 seconds. History and CSV preserve both the overall duration and the sets.
No division, summing or duplication of the original duration takes place.

## Representation and ordinary readers

Two new tables store one JSON result per legacy live/historical entry, joined
by its permanent source entry ID, registry workout ID and person ID. A stored
revision identifies the source correction revision. JSON contains modern
capabilities and sets, the original effective overall duration, a duration
selection flag and per-field origins. Origins distinguish recorded observations,
captured prescriptions and unknown values. They are internal metadata and are
included in database snapshots. Normal screens show no inferred badges.

Source entry tables, source measurements, names, targets, timestamps, identities,
basis and existing audits are untouched. Source snapshots remain available in
Original saved values. History, previous performance, charts, statistics and
exports use the same effective reader and persisted normalized results.
All-time readers fetch normalized results in two person-qualified queries,
without converting each entry again. Completion of a retained legacy draft also
persists its derived results in the completion transaction.

Correction-detail presentation reads set values already stored in new audit
extensions. The first older before-state still uses its compatibility adapter
when displaying a set-by-set comparison. This does not rebuild current results
or scan other workouts.

## Corrections and verification

A confirmed correction still appends the existing immutable before/after audit.
For a converted entry, its new after-value contains a normalized extension for
set results and provenance while retaining compatible legacy scalar fields.
Earlier audit JSON is never edited to manufacture provenance. Before-values
continue the exact previous audit state. Changes to individual fields become
recorded observations. Unchanged fields keep their origins.

Changing set durations or status deliberately switches Progress to completed-set
duration selection. The original overall duration remains available in the
original snapshot. Date, weight or repetition-only edits retain its preference.
Before a new correction, only the affected workout’s derived values are
compared against its validated source so damaged derived data cannot authorize
a new audit. Ordinary page reads do not perform that derivation. The derived rows refresh atomically with the audit in the same locked transaction.
A failed correction rolls back both. Ordinary writes cannot alter normalized
tables directly. Full verification checks provenance transitions in audits,
source/owner/revision associations and exact derived JSON against source history.
Missing or stale derived rows fail safely. Deletion cascades source associations,
retains its confirmed audit workflow and refreshes surviving derived results.

## Migration and recovery

Startup never converts or migrates. Explicit maintenance verifies source storage,
copies a distinct candidate using SQLite backup, runs released migrations in
order and adds only the new representation. Every schema-14 source table cell
is compared exactly. Configuration capture/verify, original file digest and
manifest checks remain. Candidate activation requires exact DDL, full integrity,
foreign keys, logical audit chains and normalized provenance consistency.

A failure keeps the original selected and preserves the failed candidate.
An unsafe legacy entry is identified by permanent entry ID and refuses activation,
rather than guessing. Matching-version migration is a read-only no-op. Unique
entry associations prevent duplicates. Archives remain usable with supported
older readers and explicit upgrades. Restore never silently downgrades.

## Deferred cleanup

Keep original readers, frozen schemas and audit validators for supported archives.
Legacy chart branching has been consolidated, but legacy source parsers,
basis overlays, original-value presentation and raw audit compatibility remain
necessary. Reconsider redundant presentation paths only after those supported
archive/correction cases remain covered in a later release.

Older archives still execute released prerequisites, including the previously
approved schema-14 Garmin precision migration where applicable. The schema-15
step changes none of those source values or rules. A schema-14 to 15 upgrade
compares every original cell exactly.
