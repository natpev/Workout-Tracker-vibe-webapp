# Local performance checks for Workout Tracker

**SHAMELESSLY VIBE-CODED 🤖**

This application was built with a healthy dose of AI, questionable amounts of confidence, and minimal human supervision. It appears to work, but don’t mistake that for a warranty. Use at your own risk, and keep backups.

## How to reproduce the comparison

From the repository root, use the development environment in [TESTING.md](TESTING.md).
The benchmark initializes temporary databases at the imported application’s target
schema and discards them on exit.
It accepts no database location and never connects to Garmin. Run the same harness
against both versions in separate Python processes. The older version can take
several minutes because of the repeated trend calculations.

```sh
baseline=$(mktemp -d)
git archive c4000903b6882d2e7ee3551b4551ca584d504ec2 | tar -x -C "$baseline"
for scenario in trends small large extended; do
  PYTHONPATH="$baseline" .venv/bin/python tools/performance.py "$scenario"
  PYTHONPATH=. .venv/bin/python tools/performance.py "$scenario"
done
```

The tables in the next sections retain the measured 1.2.0 comparison. To rerun
that specific release, archive `ce34428e63989703af53d88f4cb67b0c68cd0fa3`
and use its path instead of `PYTHONPATH=.` for the release process. The checked-out
application otherwise measures the current release.

Use `--repeats` to choose 2–20 warm runs. There is no profiling on normal
requests. Output contains only synthetic scenario sizes, stage names, elapsed
times and counts. Temporary directories used by the benchmark are separate
from the source copy made by the example command.

### Environment and workloads

The comparison used 1.1.1 at c400090 and 1.2.0 on the same shared Debian 13
x86-64 cloud machine (AMD EPYC 9V74, two CPUs of quota, 8 GiB memory limit,
Python 3.12.14, SQLite 3.53.1, Flask 3.1.2). Flask's local test client measures
server work through response construction, including Jinja. Network transit,
browser layout, Gunicorn scheduling and production hardware are outside this test.

| Synthetic data before timed requests | Small | Large | Extended |
| --- | ---: | ---: | ---: |
| Completed live workouts | 5 | 150 | 150 |
| Historical workouts | 5 | 150 | 150 |
| Confirmed corrections | 1 | 30 | 30 |
| Routines / exercises with custom artwork | 2 / 4 | 20 / 40 | 20 / 40 |
| Ego Lifts with creation audits | 20 | 5,000 | 5,000 |
| Days with body-weight readings | 20 | 1,000 | 3,000 |
| Manual / Garmin readings with audits | 10 / 10 | 500 / 500 | 1,500 / 1,500 |

Each dataset uses one synthetic person and two exercises per routine. Both
live and backdated sessions include skipped sets. Live sessions include an
explicit zero. Progress selects one exercise over all dates. Ego History
filters to one of the two exercises with lifts, half of the attempts. The
extended scenario repeats the body-weight page with a longer history.
Standalone trend tests use a separate ordered list with one reading per day.

### Reading the numbers

Each timing row shows **first call / warm median / warm p95 in milliseconds**,
measured with `time.perf_counter()`. First means the first call for that
operation in a new scenario, after seeding and startup verification. Templates
and OS caches may be shared across operations. With four warm samples the
nearest-rank 95th percentile is the slowest sample. Background load varied
during the baseline. The release sample ran during a pause in test activity
after CPU throttling affected preliminary runs. The percentages reflect
observed elapsed times and can include scheduling differences. Median reduction is
`100 × (1 − new median / old median)`. Negative values indicate a slowdown.
Use these results for scale and repeat on your own test hardware before
drawing conclusions about small differences.

Each start creates a fresh draft. Draft discard, form preparation and following redirects
are outside the timed POSTs. Autosave verifies the returned revision. Workout
entry and next exercise time the first and second exercise screens separately.
The ordinary session opens a locked database session and reads `SELECT 1`.
Full verification calls `inspect_storage`. SQLite integrity times just
`PRAGMA integrity_check` on an already open connection.

## Large database and extended body-weight history

| Operation | 1.1.1 first / median / p95 | 1.2.0 first / median / p95 | Median reduction |
| --- | ---: | ---: | ---: |
| Ordinary session | 223.61 / 182.87 / 208.80 | 1.70 / 1.20 / 1.24 | 99.3% |
| Full verification | 213.98 / 155.30 / 183.72 | 215.48 / 307.76 / 415.28 | -98.2% |
| SQLite integrity | 17.23 / 16.76 / 17.20 | 20.38 / 18.77 / 20.77 | -12.0% |
| People | 391.68 / 351.90 / 377.38 | 31.77 / 2.43 / 3.68 | 99.3% |
| Dashboard | 583.75 / 617.81 / 682.71 | 46.37 / 35.54 / 37.34 | 94.2% |
| Library | 644.35 / 650.25 / 657.62 | 51.20 / 41.87 / 107.32 | 93.6% |
| Routine editor | 340.75 / 319.65 / 385.34 | 12.68 / 2.63 / 2.89 | 99.2% |
| History | 426.48 / 384.44 / 394.83 | 17.37 / 9.65 / 10.66 | 97.5% |
| Progress | 426.87 / 379.30 / 402.40 | 46.90 / 35.04 / 44.66 | 90.8% |
| Body weight | 2,594.99 / 2,642.45 / 3,113.91 | 39.18 / 28.53 / 31.85 | 98.9% |
| Ego selection | 551.31 / 574.60 / 669.70 | 7.25 / 3.11 / 3.20 | 99.5% |
| Ego recording | 717.37 / 613.33 / 651.55 | 20.91 / 14.64 / 15.74 | 97.6% |
| Ego History | 709.06 / 792.71 / 922.77 | 19.95 / 14.71 / 15.34 | 98.1% |
| Settings | 1,008.83 / 799.63 / 858.23 | 15.82 / 3.35 / 3.47 | 99.6% |
| Start | 190.89 / 189.07 / 190.61 | 5.73 / 4.31 / 4.86 | 97.7% |
| Workout entry | 675.81 / 615.09 / 700.62 | 38.26 / 5.33 / 5.88 | 99.1% |
| Next exercise | 490.21 / 812.58 / 926.89 | 6.81 / 6.61 / 6.92 | 99.2% |
| Autosave | 261.43 / 245.45 / 289.24 | 4.23 / 3.84 / 3.91 | 98.4% |
| Record Ego Lift | 191.90 / 358.63 / 458.40 | 4.42 / 4.66 / 5.97 | 98.7% |
| Body weight 3000 | 44,302.57 / 21,346.69 / 52,659.52 | 134.43 / 89.55 / 106.18 | 99.6% |

## Body-weight trend calculation alone

| Operation | 1.1.1 first / median / p95 | 1.2.0 first / median / p95 | Median reduction |
| --- | ---: | ---: | ---: |
| Trends 1000 | 2,590.98 / 2,313.07 / 2,488.67 | 10.76 / 6.26 / 9.92 | 99.7% |
| Trends 3000 | 20,676.36 / 19,551.30 / 28,685.49 | 23.16 / 24.68 / 34.85 | 99.9% |

## Small database

| Operation | 1.1.1 first / median / p95 | 1.2.0 first / median / p95 | Median reduction |
| --- | ---: | ---: | ---: |
| Ordinary session | 6.48 / 6.32 / 8.45 | 1.68 / 1.38 / 1.48 | 78.2% |
| Full verification | 5.48 / 6.50 / 7.08 | 7.35 / 8.48 / 8.78 | -30.6% |
| SQLite integrity | 0.40 / 0.36 / 0.39 | 0.38 / 0.22 / 0.27 | 38.1% |
| People | 44.90 / 13.46 / 15.32 | 30.29 / 2.80 / 3.27 | 79.2% |
| Dashboard | 47.43 / 33.36 / 40.13 | 17.45 / 4.85 / 5.16 | 85.5% |
| Library | 40.17 / 27.54 / 31.13 | 19.86 / 6.96 / 7.31 | 74.7% |
| Routine editor | 28.27 / 14.18 / 17.88 | 15.94 / 3.51 / 3.99 | 75.3% |
| History | 25.11 / 22.26 / 22.87 | 15.72 / 6.27 / 6.79 | 71.9% |
| Progress | 48.03 / 19.92 / 37.50 | 27.73 / 6.49 / 7.59 | 67.5% |
| Body weight | 33.65 / 21.97 / 26.30 | 17.42 / 3.82 / 3.98 | 82.6% |
| Ego selection | 24.12 / 20.30 / 20.81 | 7.96 / 3.35 / 4.97 | 83.5% |
| Ego recording | 29.48 / 18.37 / 19.97 | 10.33 / 3.14 / 3.39 | 82.9% |
| Ego History | 17.83 / 15.90 / 17.39 | 7.57 / 2.85 / 3.54 | 82.1% |
| Settings | 44.63 / 26.03 / 49.83 | 16.61 / 3.66 / 4.57 | 85.9% |
| Start | 13.47 / 14.59 / 17.02 | 4.75 / 5.02 / 5.50 | 65.6% |
| Workout entry | 52.91 / 29.20 / 31.43 | 43.92 / 6.99 / 8.07 | 76.0% |
| Next exercise | 22.91 / 21.41 / 26.95 | 6.71 / 8.66 / 13.13 | 59.6% |
| Autosave | 10.38 / 10.30 / 10.75 | 6.36 / 5.73 / 6.63 | 44.4% |
| Record Ego Lift | 12.80 / 11.25 / 13.18 | 6.08 / 6.70 / 8.23 | 40.5% |

## Where the time went

One additional warm GET per page on the large database used `cProfile` with a
monotonic timer. Cells show 1.1.1 → 1.2.0. The profiler adds overhead, and
inclusive times overlap. For example, artwork includes SVG sanitization and
history reconstruction includes SQL. These times should not be summed or
compared directly with the uninstrumented request times above.

| Page | SQL execute calls | SQLite ms | History reconstruction ms | Analytics ms | Artwork ms | SVG validation ms | Template ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Dashboard | 38,362 → 3,621 | 607.43 → 21.38 | 288.41 → 44.05 | 9.00 → 5.56 | — | 27.04 → — | 15.34 → 5.36 |
| Library | 30,553 → 3,628 | 376.87 → 22.69 | 114.74 → 33.79 | — | 239.31 → 7.72 | 220.52 → 5.06 | 10.67 → 8.93 |
| History | 25,569 → 342 | 207.50 → 7.91 | 105.21 → 4.13 | — | — | 43.44 → — | 54.23 → 3.80 |
| Progress | 21,668 → 3,616 | 253.52 → 21.86 | 110.69 → 34.62 | — | — | 11.53 → — | 10.94 → 8.87 |
| Ego selection | 17,773 → 21 | 230.02 → 1.65 | — | — | 2.53 → 1.52 | 41.33 → 0.94 | 2.06 → 1.73 |

Dashes mean that the measured function did not run. SQLite time counts
self time in the Python SQLite methods visible to the profiler, including
explicit fetching. Some implicit cursor iteration is charged to its caller.
History measures the full corrected snapshot reader `history.all_completed`
or the targeted `history.page` when paging. Analytics covers consistency and
lifting summaries. Artwork measures `exercise_icons.pairs`, SVG validation
measures `sanitize` across the whole request, and template time measures
Jinja rendering.

## What changes the cost

* Ordinary sessions verify the selected file and schema without replaying
  every audit. Startup, readiness and explicit maintenance still pay the
  cost of complete verification as records grow. In 1.2.0 standalone full
  verification also checks the workout registry, historical preparations
  and correction chains through the maintenance validator.
* The dashboard shares one corrected history among its calculations.
  Lifetime totals and all-time Progress still depend on the amount of history.
  History uses corrected chronology to choose which workouts to reconstruct.
* The Ego preview fetches five rows. Paged lists limit the amount of HTML
  rendered, and reaching older details can require an extra page request.
  The exercise artwork lookup keeps SVG safety checks.
* The trend calculation sorts observed days, then adds and removes each exact
  daily mean once per calendar window. Body-weight charts still process all
  readings in the selected range even though the details are paginated.
* SQLite `EXPLAIN QUERY PLAN` on a fresh schema-14 database showed index
  lookups on `ego_lifts_person_exercise`, `body_weights_person_time` and
  the exercise-icon primary key. Looking up a workout's newest correction
  uses the existing unique index on workout and revision. Workout filtering
  still scans candidate snapshots and sorts corrected dates. Ego personal
  records still rank matching attempts in SQLite. No indexes were added.
* Run correctness and query-count tests independently. Fixed millisecond
  thresholds are unreliable on shared hardware.

## Version 1.3.0 mixed historical measurements

`tools/history_performance.py` accepts no storage path. It creates one synthetic
person with 300 legacy workouts (600 legacy exercise entries), explicitly upgrades
the temporary candidate, then adds 300 modern workouts with completed and skipped
sets. The routine has a weighted row and a timed plank. No correction or real
household data is used in this focused benchmark.

```sh
baseline=$(mktemp -d)
git archive ce34428e63989703af53d88f4cb67b0c68cd0fa3 | tar -x -C "$baseline"
PYTHONPATH="$baseline" .venv/bin/python tools/history_performance.py
PYTHONPATH=. .venv/bin/python tools/history_performance.py
```

The same Debian/Python/SQLite environment described above ran these two processes
sequentially while test suites were idle. Each operation has one first call and
ten warm calls. Nearest-rank warm p95 is the slowest of those ten samples.

| Operation | 1.2.0 first / median / p95 ms | 1.3.0 first / median / p95 ms | Median change |
| --- | ---: | ---: | ---: |
| All-time Progress | 192.50 / 127.34 / 157.30 | 171.69 / 125.26 / 365.27 | 1.6% faster |
| Initial History page | 22.31 / 10.78 / 11.42 | 21.26 / 11.98 / 13.25 | 1.20 ms slower (11.1%) |

The small median differences do not establish a reliable speed improvement.
History reads additional normalized set/provenance data; Progress now renders
only weight and duration points, with one timed point per occurrence. The slowest
Progress sample shows shared-runner variability and is retained in the table.
These are local server construction times, not network/browser timings or a
promise about every machine.

Explicit upgrading of the same 600 legacy entries through the supported older
prerequisites took 378 ms to schema 14 and 511 ms to schema 15. That additional
normalization and comprehensive validation cost is paid during maintenance.
Ordinary reads fetch stored normalized results, check their shape, ownership and
revision, and do not rederive them. A container regression patches the derivation
function to fail while History and Progress still render. Corrections verify and
refresh only their affected workout. Full maintenance continues to recompute and
validate every normalized result and its provenance.

The retained v1.2.0 comparison above documents the separate verification,
body-weight and pagination improvements. Those paths and their safety tests remain.
