# Development and release testing

**SHAMELESSLY VIBE-CODED 🤖**

This application was built with a healthy dose of AI, questionable amounts of confidence, and minimal human supervision. It appears to work, but don’t mistake that for a warranty. Use at your own risk, and keep backups.

## Disposable development

Use a virtual environment and an explicitly new storage path. Never point tests at
household data. Install requirements-dev.txt and requirements-browser.txt; use
Playwright's installed Chromium or WORKOUT_CHROMIUM. PDF tests also use pypdf.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt -r requirements-browser.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python -m pytest -q
```

The complete container-enabled run requires Docker and the current image:

```sh
docker build -t workout-tracker:local -t workout-tracker:phase8-review .
WORKOUT_CONTAINER_TESTS=1 .venv/bin/python -m pytest -q
```

phase8-review is the retained test image tag, not an old release. Tests clear Docker
endpoint/context selectors and use the local socket. Temporary containers/bind
mounts/loopback ports contain synthetic records only. Managed cloud builds use the
existing pip_ca BuildKit secret for verified TLS; never disable certificates.

## Coverage and claims

Retained backend/Chromium/Docker tests exercise earlier schema/readers, safeguards,
updater, SVG security, history, defaults, reports and responsive layouts. New release
tests cover all seven capabilities, one weight, explicit statuses/NULLs, partial
save/resume/completion, append-only set corrections, body trends/edits, mocked
per-person Garmin, safe downloads and PDF/CSV parsing. Failure injections preserve
original selection/storage and reject unsafe candidates.

Acceptance includes temporary fresh Compose initialization, actual Gunicorn browser
workflows and restart persistence, plus real container CLI schema-12 upgrade with
synthetic legacy conversions/corrections/drafts/icons/preferences. No physical
server, ARM, iPhone/Safari or real Garmin-account claim is implied. Official Garmin
documentation/SDK was reviewed; all authenticated API calls are mocked.

See RELEASE_1_0_0_TEST_REPORT.md for actual run counts, defects and remaining limits.
Commands were checked against Compose and the real CLI, not invented from plans.
The per-release README/link/command and plain-English notes checks are mandatory.

## Patch 1.0.1 verification

695 backend/script tests passed, plus 16 relevant Chromium cases and two Docker
integration cases (713 distinct checks, zero failures). The complete backend
suite includes token transport, HTTP 406/other safe status codes, cached-token
reuse, retained connection settings and unchanged local weight records. Transport
mocks inspect actual urllib request headers rather than replacing the adapter.
The production image repeats the token/JSON/error checks with networking disabled;
a real schema-13 code-only updater cycle preserves database bytes and selection.

Library browser cases cover 320/390/844/768/1280 widths in Light/Dark, full-width
names beneath top-right actions, long-name truncation, viewport-safe dropdowns,
keyboard/focus/Escape/outside-click behavior and correct editor/deletion links.
Six additional browser cases cover Garmin settings and body-weight workflows.
No real Garmin credentials/accounts or production data were used. This focused
patch did not rerun every browser/Docker case from the 1.0.0 release.

README was opened/reviewed and updated for 1.0.1 and the Library layout. Installation
and update commands were checked against the existing CLI/Compose configuration;
local documentation links and shell examples validated. Version-matched plain-English
release notes are in releases/1.0.1.json. Schema remains 13; neither the existing
host service nor repository v4 needs replacement for this patch.

## Patch 1.0.2 verification

751 backend/script tests passed, including 56 new Garmin synchronization regressions.
Coverage includes numeric epoch milliseconds and aware ISO timestamps with matching
UTC identities, exact gram-to-pound conversion, retained source units/values,
multiple daily readings, duplicate retries, malformed/missing/nonfinite/unrealistic
values, whole-batch rejection, revised-reading audits and person isolation.
Untyped legacy imports remain unchanged; conflicting old values refuse the whole
transaction. Cancellation/unexpected errors release owned claims without logging
private exception text. Tests cover abandoned five-minute leases and prevent a late
worker from importing or clearing a newer claim. No released DDL changed.

Three Docker integration cases passed: packaged token/JSON/status handling,
real disposable SQLite gram imports and exception recovery, plus the actual
v4/independent-host schema-13 code-only update cycle. The latter preserves the
original database bytes, selected file, verified backup and working health.
The image was rebuilt from the patch source; no server deployment was performed.

README was opened and reviewed against the CLI, Compose configuration, features,
installation/update/recovery commands and local file links. Versions, safe retry
instructions and retained-legacy-import behavior were updated. Plain-English notes
are in releases/1.0.2.json. Schema remains 13; no migration or host updater refresh
is needed on an existing schema-13 installation.

All remote Garmin responses are synthetic. The current public OpenAPI still claims
kilograms/ISO text, conflicting with the reported gram/millisecond wire response;
see GARMIN.md for the explicit adapter policy and safety envelope. No real Garmin
account, physical iPhone/Safari or production database was tested. This focused
patch does not claim a rerun of every older browser or Docker case.

15 real Chromium cases passed on the final source: seven-capability workout entry,
autosave/resume/completion, historical corrections and backup/restore, body-weight
management/Garmin/settings/downloads, and sanitized unexpected-error/retry recovery.
Phone portrait/landscape, narrow/tablet/desktop widths and Light/Dark are covered.
The new failure/recovery cases run at 390×844 and 844×390 in both themes. No
physical device or Safari testing is claimed. Total: **769 distinct tests passed,
zero failed or skipped** across the complete backend suite and these selected
browser/Docker suites.

## Release 1.1.0 verification

The release keeps schema-13 objects frozen and uses an explicit schema-14 candidate.
Configuration tests capture all library/default/routine fields and permanent IDs,
including 2×15, 3×12, 4×8, timed/combined settings and independently customized
settings for another person. Both library and routine reset injections refuse
activation and preserve original bytes/selection. Separate tests prove that an
exact approved setting change works and an equivalent capability representation
is compared semantically, while unrelated history still uses exact-cell checks.

All seven live measurement combinations cover inferred completion, blank sets
remaining incomplete until Finish, NULL skipped results, zero weight/reps,
positive durations, partial-input errors, durable weight-only Done intent,
Back/Next checkpoints and all-skipped confirmation. Effective historical
corrections, cross-routine last performance and repeated skipped sessions retain
measurements and increase recommendations without modifying original snapshots.

Ego Lifts coverage includes shared exercise IDs, signed duplicate submissions,
local IANA display, independent people, active-draft isolation, confirmed/stale
corrections, audited deletion, compatible record groups, exact Epley calculations,
backup/restore and database downloads. Normal workout queries/totals remain separate.
Garmin checks verify original-gram HALF_UP rounding to tenths, preserved source
metadata/identities/timestamps/credentials/audits, unchanged Manual precision and
idempotent repeated sync. No actual Garmin accounts or production data were used.

README was opened/reviewed against real features, CLI options, Compose, installation,
upgrade/recovery procedures and local links. Commands were checked against Compose
and the actual maintenance CLI. Current version/schema examples and schema-14
confirmation were updated; the beginner opening/disclosure remain. Release notes
in releases/1.1.0.json describe the user-facing changes in plain English. The
existing browser/independent host updater and repository v4 need no new script.

Final verified coverage: **797 backend/script cases, 153 Chromium cases and 34
Docker cases: 984 distinct passing cases, no unresolved failures or skipped cases.**
The full Chromium run initially had one test navigation race: it reloaded while
Save's asynchronous POST/redirect was still pending. The test now waits for that
navigation without removing any persistence assertions; all four affected mobile
flows passed on replay. Existing combined/readability assertions follow the new
Last performed display and retain their exact value/font/contrast requirements.

All 34 Docker cases passed, including actual schema-13→14 migration, verified
backups/restores/downloads, credential exclusion, startup refusal without automatic
migration, fresh Compose/browser/restart and updater failure/recovery scenarios.
Seven critical Docker cases were replayed on the rebuilt final-source image.
Additional focused regression reruns are not double-counted. Browser coverage uses
real Chromium with mobile/desktop viewport emulation, light/dark/automatic themes
and household accents; no physical iPhone/Safari, home-server deployment or live
Garmin-account claim is made. Pre-1.0 legacy snapshots/drafts retain their explicit
compatibility representation instead of inventing per-set measurements. Older
untagged Garmin units are not guessed/repaired by this precision-only update.

## Patch 1.1.1 Ego Lifts workflow verification

Remote main already contained v1.1.0/schema 14, so the revised three-screen workflow
is a patch release. No schema, migration, workout storage, configuration-protection
or Garmin data writer changed. Existing v1.1.0 coverage remains in place.

The revised Chromium flow covers the routine-style trophy tile and spacing,
initially empty alphabetical dropdown, disabled Select button, asynchronous
selection without leaving the page, shared custom/default Start/End artwork,
separate recording form, last attempt, compatible personal records, third-tab
history, confirmed corrections/deletions and person isolation. It runs at
320/390/844/768/1280 widths in light and dark themes. Backend checks also verify
that only the selected person's newest five attempts are previewed, in order,
Progress context survives the new tab and archived exercise history remains
filterable using stable IDs.

README was reviewed against the implementation, Compose, actual maintenance CLI,
installation/update instructions and local links. Current version examples and
Ego navigation were updated; the beginner opening and full humorous disclosure
remain. Version-matched plain-English notes are in releases/1.1.1.json. The
existing browser/independent host updater and v4 need no new script. Schema-14
installations need no migration; schema-13 installations still explicitly migrate
a separate verified candidate to schema 14. No production data, actual Garmin
credentials, physical iPhone or Safari were used.

Complete regression results: **798 backend cases, 153 Chromium cases and 34 Docker
cases — 985 distinct passing cases, zero failures, errors or skips.** Additional
focused reruns are not double-counted. The packaged final image was compared by
SHA-256 against all 127 application files and reports 1.1.1/target schema 14
without opening storage. Full Docker coverage includes candidate migration,
configuration preservation, backups/restores, downloads, updater recovery and
fresh Compose/browser/restart persistence.
Seven critical Docker checks also passed on the exact rebuilt final-source image:
schema-13→14 configuration/credential preservation, Ego backup/restore/download,
fresh Compose/browser/restart, legacy upgrade compatibility, both Garmin transport
regressions and the actual v4 host-updater migration. These replay cases are not
added to the 985 distinct-test total.

## Continuous integration

[Workout Tracker checks](../.github/workflows/quality.yml) runs on each branch
push, including main. Three Ubuntu jobs cover Python syntax, Ruff, the complete
backend suite (including release metadata, migrations, configuration preservation
and updater recovery), Chromium and Docker. The Docker job compares packaged
release metadata with the checkout. Branch smoke tests cover startup refusal,
Compose, schema-14 migration and recovery, mocked Garmin and a code-only v4 update.
Pushes to `release/*`, main and manual runs include the full Docker suite. Run the complete local
container-enabled command above before merging. Once the workflow is on main,
**Actions → Workout Tracker checks → Run workflow** also lets you run the full
suite on a release branch.

The jobs use temporary synthetic storage, a non-root runner, local Docker and a
Playwright-managed browser. They require no home server, production credentials or
pull request. They publish no test data or images.

## Version 1.2.0 verification

Release checks used Debian 13, Python 3.12.14, local Chromium and the managed
rootless Docker daemon. All storage and Garmin credentials were synthetic.

The complete backend run passed **870 cases**, including candidate migrations,
configuration preservation, NULL/zero history, backup/restore/download, corruption,
foreign keys, audit consistency, Garmin races and updater recovery. The complete
Docker run passed **34 cases**, including real container replacements, schema-14
storage, compatible v4 updates, failure recovery and Compose restart persistence.

The Chromium run initially passed 153 cases and failed six large-icon cases.
Those fixtures migrated schema 11 to 12 after starting their server. The new
worker-generation safeguard correctly required a restart and left appearance
controls unavailable. Those fixtures now migrate before server startup, matching
the supported maintenance procedure. All six replay cases passed. The final distinct result is **159 Chromium
cases passed**, with no unresolved failures or skips. The cases were replayed without
weakening their upload, preservation, accent or responsive assertions. See the
release verification report for final results.

New Chromium checks cover migrated drafts, focused inputs and stale autosave
responses, accessible error relationships, overlapping chart points, Ego preview
Retry and complete Progress-filter round trips through correction and deletion.
The retained suite covers portrait/landscape phones, tablets, desktop and both
themes. No physical iPhone/Safari, live Garmin account or home server was tested.

The README was reviewed against current features, real CLI flags, Compose,
installation, recovery, filenames and local links. Commands were checked against
Compose and Bash syntax without running them on a production server. The
beginner opening and full disclosure remain. Release notes are version-matched
plain-English claims in releases/1.2.0.json. No database schema change is needed.
See [PERFORMANCE.md](PERFORMANCE.md) for before/after timings, percentiles,
workloads and measurement limits.

Hosted runners set COMPOSE_BAKE=false to use Compose's direct builder, matching
the local integration run. Newer Bake versions otherwise require a separate
filesystem entitlement for the external trusted CA secret. Docker builds,
verified TLS and all container assertions remain enabled.

The independent updater explicitly uses Compose's direct builder. This avoids
new Bake filesystem-entitlement requirements for the configured external CA
secret while retaining verified TLS, the fixed Docker command set and builds.
Existing services acquire this behavior through an explicit host-service refresh.

CI checks out repository history because the retained mobile screenshot test
reads its original baseline commit. A shallow checkout cannot run that assertion.

## Version 1.3.0 verification

The reviewed v1.2.0/schema-14 baseline passed all 870 backend tests. The release
adds real schema-9/10 legacy fixtures upgraded through 15, field provenance,
original-cell and file preservation, exact configuration checks, audit
transitions, candidate failure, restored archives, deletion, NULL/zero and
corrected duration cases. The conversion-focused backend fixtures convert 133
legacy source entries per full run, including 120 in the primary matrix and 13
from the retained basis-conversion household. Four new Chromium cases add 36
legacy entries and check phone/desktop sizes in both themes. The new real-image
Docker rehearsal adds nine legacy entries and verifies candidate conversion,
backup/restore and absence of request-time conversion or startup migration.

The old repetition-chart assertions now assert absence of those graphs and
retain checks for the same values in effective history, reports and CSV.
Keyboard overlap coverage now uses coincident weight points. Compact previous
performance assertions follow the requested Latest text. No data-protection,
migration or autosave assertion was removed to obtain a passing result.

README features, installation commands, CLI flags, Compose configuration, links
and recovery instructions were reviewed. Commands were checked against Compose
and the real maintenance CLI. The beginner opening and disclosure remain.
Schema 15 requires explicit consent and a separate candidate. All development
uses disposable data. Final results and measured request times are recorded in
the release verification report.

The retained schema-3 browser completion/resume test also exposed and now covers
SQLite Row compatibility in compact previous-performance formatting. A small
backend regression checks that boundary directly. Final verification outcomes
are recorded in the release report; the first full local Chromium run included
outdated chart expectations and this formatting error, so its initial failures
are not counted as a passing suite.

A later main workflow replay exposed a retained navigation race: a stale
tab-local focus marker treated every successful workout GET as an active draft.
Two deterministic Chromium cases now complete/discard a workout from a separate
transaction while its old tab remains open. They verify active-draft redirection
still works, then require the dashboard to remain visible after completion or
discard. Both cases failed on the old helper. The helper now reads the server's
release marker and rechecks the current tab marker before changing navigation.

Another parallel hosted run exposed typing before the deferred autosave script
finished loading. Two retained-schema tests hold the script response and type
weight/repetitions or an invalid zero duration; both failed on the old script.
Two modern per-set cases cover early Done plus zero weight and invalid duration.
Initialization now notices differences from rendered defaults and uses the same
serialized autosave path. These checks preserve text, focus, zero and server
validation; ordinary unchanged forms produce no new request.

## Version 1.4.0 verification

Run the backend, Chromium and full opt-in Docker commands above. Include
tests/test_native_conversion.py, tests/test_start_sync.py, the seven capability
cases and tests/test_release130_browser.py. The scale rehearsal builds only
synthetic records, including 30 submitted forms with 210 snapshots and two
unused forms with 14. The archived Weight Basis fixture independently tests
prior conversions. Exercise a failed final report write and retry, then verify
the selected source bytes and original backup. Test the actual packaged upgrade
from 15 and the same-version update on 16. An unavailable household backup does
not constitute a successful real-data rehearsal.

### Schema 16 rehearsal results

The conversion tests use disposable generated sources. The historical backup
named in the approval record was unavailable. These are independent fixtures,
so do not add their counts or treat any count as a migration requirement.

| Fixture | Results checked |
|---|---|
| Mixed history | 233 legacy entries, including 205 with target-derived reps, 19 recorded durations and nine weight skips. All five one-minute planks retained two 60-second sets. |
| Mixed history | 19 defaults, 28 overrides, 30 submitted forms with 210 snapshots and one matching workout per form. Two unused preparations with 14 snapshots and 13 discarded sessions with 101 entries were excluded. |
| Mixed history | 36 completed sessions plus one draft, 265 entries and 702 sets at activation. The draft with eight entries and 22 incomplete sets resumed and finished. |
| Corrections | 225 assignments and 232 revisions. Later corrections on seven records remained effective without applying the earlier weight conversion again. |
| Repetition modes | 54 recorded repetition lists including 26 with required repetitions. Every set sequence remained 12, 10, 0 against a target of 15. The same test checks 22 permanent settings and retirement of an acknowledged prompt while retaining the reading and audit. |

All three selected schema 15 files matched their pre-upgrade digests after
activation. Each generated report recorded completed checks and an activated
outcome without warnings or discrepancies. Reports belong in private external
storage. Recreate the inputs with the tests instead of checking in databases
or generated reports.

Earlier source writers in `tests/archive_inputs` are test fixtures only.
Browser tests create the source, run an explicit candidate upgrade and serve
schema 16. Readiness refusal on old storage has separate coverage. The release
review checked the README installation, Compose and CLI commands, update
confirmation, recovery, release notes and local documentation links.
