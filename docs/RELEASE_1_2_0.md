# Workout Tracker 1.2.0 verification

**SHAMELESSLY VIBE-CODED 🤖**

This application was built with a healthy dose of AI, questionable amounts of confidence, and minimal human supervision. It appears to work, but don’t mistake that for a warranty. Use at your own risk, and keep backups.

Application version 1.2.0 uses database schema 14. The baseline was remote main
at c4000903b6882d2e7ee3551b4551ca584d504ec2, version 1.1.1. No production database,
server deployment or live Garmin account was accessed. Use Git main's release
commit for the exact source identity.

## Reliability findings

The consolidated request did not number its original twelve findings. The table
groups the reliability and presentation defects into twelve entries. Performance
changes are reported separately below.

| Finding | Implementation and verification |
| --- | --- |
| Garmin connection race | Per-person private-file intent registered before HTTPS, checked before committing either result or error. Delayed success/failure, disconnect, competing connect, independent people, interruption and timeout tests pass. |
| Updater replacement recovery | Separate environment staged and checked first. Activation probes Unix/HTTP listeners and restores the prior selection/service on failure. Seven disposable replacement cases pass, plus retained updater tests and real container update rehearsals. |
| Autosave input interference | Preserve raw focused controls and duration pairs, serialize saves and ignore outdated acknowledgments/errors. Chromium covers migrated and current drafts, cursor, navigation and normalization. |
| Historical repetitions | Compatibility reader plots saved actual reps including zero. Migrated schema 10/11/12 comparisons check charts, details and both CSV formats. |
| Accessible measurement errors | Stable error IDs, input relationships and set numbers, corrected states and retained focus. Chromium exercises combined measurement and historical forms, body weight and Ego inputs. |
| Lost Progress filters | Separate Progress parameters travel through Ego filtering, paging, edit/correction/delete redirects and tabs. Complete Chromium round trip and owner-qualified backend lookups pass. |
| Stale permanent deletion | Signed target/person-bound review includes defaults, configurations, set rows, associations and audit state. Defaults, routine, rename and historical association changes reject old confirmations. |
| Numeric boundary failures | Bounded plain-decimal manual parser retains thousandths, refuses exponents/nonfinite/long/over-precise input. Boundary tests and browser validation pass. Garmin keeps independent one-decimal handling. |
| Early report dates | Unrepresentable preceding periods display Unavailable. Frequency charts omit unrepresentable periods. Tests include year one, year 9999, leap and year boundaries, PDF and empty ranges. |
| Generic browser titles | Jinja title blocks describe the screen and safely escape person names. Chromium checks descriptive Progress and Ego titles. |
| Chart/correction/unknown displays | Set/date/meaning tooltips support Tab/arrows/Escape and repeated taps. Existing before/after audits provide readable changes. NULL recommendation shows Not recorded. |
| Async and scheduler clarity | Ego preview and Garmin loading/failure/Retry prevent duplicate submissions. Schedule-enabled wording explicitly does not claim network reachability. Mocked failure/recovery and browser tests pass. |

## Performance

Warm medians in milliseconds on the same two-CPU-quota Debian 13 cloud machine.
The large dataset has 150 completed live and 150 historical workouts, 30
corrections, 40 exercises, 20 routines, 5,000 Ego attempts and audits, and 1,000
body-weight days. The extended dataset has 3,000 body-weight days.

| Operation | Baseline | Release | Reduction |
| --- | ---: | ---: | ---: |
| Routine dashboard | 617.81 | 35.54 | 94.2% |
| Workout entry | 615.09 | 5.33 | 99.1% |
| Autosave | 245.45 | 3.84 | 98.4% |
| Workout History | 384.44 | 9.65 | 97.5% |
| Progress | 379.30 | 35.04 | 90.8% |
| Body weight, 1,000 days | 2,642.45 | 28.53 | 98.9% |
| Body weight, 3,000 days | 21,346.69 | 89.55 | 99.6% |
| Ego History | 792.71 | 14.71 | 98.1% |
| Ordinary database session | 182.87 | 1.20 | 99.3% |

Standalone trends fell from 2,313 to 6.26 ms for 1,000 days and 19,551 to
24.68 ms for 3,000 days. Full verification rose from 155 to 308 ms with expanded
logical checks. Full verification remains at startup, readiness and maintenance
boundaries. Every session checks selection, identity, exact DDL and generation.
No integrity result is cached to authorize writes.

[PERFORMANCE.md](PERFORMANCE.md) provides cold/median/p95 results for small and
large workloads, detailed stages, SQL plans and reproducible commands.
Four warm samples make p95 the slowest sample. Baseline background load varied,
so scheduling contributes to measured differences. Hardware targets are indicative.

## Data preservation

Released schema definitions and migrations are unchanged. No migration is added.
Configuration capture/verification tests preserve customized library defaults,
routine settings and permanent Weight Basis. Historical snapshots, actual
measurements, skipped sets, NULL/zero, effective corrections and audit chains
remain intact. Ego totals stay independent. Garmin provenance and idempotency
remain, with credentials in private external files and excluded from downloads.
Candidate failures retain original databases and manifests. All development used
disposable synthetic storage.

## Final local tests

- Backend and script checks passed 870 cases.
- Chromium passed 159 distinct cases, including six corrected fixture replays.
- Docker passed all 34 cases.
- Updater replacement passed seven cases within the backend total.
- Python compilation, Ruff critical-error lint, release metadata, README commands
  and local links passed.
- The packaged image was compared with all application source files.
- No tests were removed or weakened. Initial failed fixture setup was corrected
  to migrate before the application starts, matching the supported workflow.

## Remaining limits

Damage outside records touched by an ordinary request can first appear during
full verification. External SQLite tools must remain offline during writes.
Full readiness checks grow with stored history. All-time analytics and chart
data still process matching records. Body-weight detail pagination bounds HTML,
while its chart still uses the full selected range. Corrected history ordering
still scans candidates and sorts effective dates. No new index was justified.

Host replacement tests use simulated systemd with real child-process listeners.
Abrupt power loss/SIGKILL and unrecoverable disk failures can prevent rollback.
Retained service/configuration recovery files support manual investigation.
No physical server, iOS/Safari or live Garmin claims are made. GitHub-hosted CI also runs against the release branch. Its first Docker run
exposed a newer Compose/Bake entitlement requirement. The updater now fixes the
direct-builder setting in its filtered command environment. The same real Docker
tests exercise that path. Hosted job results are recorded in GitHub Actions.
