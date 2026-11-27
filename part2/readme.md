# Part 2 QuickShelf pipeline

Database initialization, the resumable crawler and read-only coverage reporting
and verified performance analytics are implemented. Dashboard and AI assistant
are not implemented yet.

Run these commands in PowerShell from the repository root using Python 3.10+:

```powershell
.\.venv\Scripts\python.exe -m pip install -r part2\requirements.txt
.\.venv\Scripts\python.exe -m part2.main
```

This creates `part2/data/quickshelf.db` and all seven tables defined in
`part2/models`. Running it again preserves existing rows and creates any missing
tables. The database location is anchored to the source directory, independent
of the working directory. Generated database files are ignored by Git.

SQLAlchemy models are the schema source; there is no separately maintained
`schema.sql`. Initialization does not migrate existing table definitions. Schema
changes to an existing database will need an explicit migration.

Every connection enables SQLite foreign-key enforcement and waits up to 30 seconds
for database locks. Use `session_scope(engine)` for writes that must commit or
roll back together, such as observations and their checkpoint:

```python
from part2.database import initialize_database, session_scope

engine = initialize_database()
try:
    with session_scope(engine) as session:
        # Add the accepted page, observations and progress in this transaction.
        pass
finally:
    engine.dispose()
```

Run the current tests:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s part2/tests -v
```

## Collect QuickShelf data

Start the supplied server in one terminal:

```powershell
.\.venv\Scripts\python.exe Quick_Shelf\quickshelf_mock.py
```

Start collection in another terminal from the repository root:

```powershell
.\.venv\Scripts\python.exe -m part2.main crawl
```

The default scope is every discovered store and keyword for November 1–14, 2026.
Stores, keywords, the run and all jobs are saved before page collection starts.
Each job is a store × keyword × day. Progress is logged to the terminal.

Press Ctrl+C to stop. Run the same command again to resume the latest unfinished
run with the same API URL and date range. Jobs left running by a force kill are
also recovered. Completed jobs are skipped; partially collected jobs start at
their first missing accepted page. If the previous matching run completed, a new
collection is created. Use an explicit run ID to revisit any existing collection:

```powershell
.\.venv\Scripts\python.exe -m part2.main crawl --resume 1
```

Use `--fresh` to create a new run even if an unfinished matching run exists. For
a smaller collection, alternate server or isolated database:

```powershell
.\.venv\Scripts\python.exe -m part2.main crawl --start-date 2026-11-05 --end-date 2026-11-05 --database part2/data/sample.db
```

`--base-url` selects another server. Resume requires the original server URL and
uses the original saved jobs; it does not rediscover or add stores or keywords.
Use only one crawler process at a time for a database. There are no worker leases
or coordination between concurrent crawlers yet.

## Responsibilities and trust rules

- `crawler/api_client.py`: standard-library HTTP calls, request spacing, timeouts
  and bounded retries. Every search attempt is passed to the coordinator for
  persistence, including failed attempts. Permanent client errors are not retried.
- `crawler/crawler.py`: discovery, task execution, response validation and moving
  between pages and tasks.
- `crawler/checkpoint.py`: SQLite runs, job creation, attempts, observations and
  recovery. An accepted page, its observations and progress commit together.

Timeout is 12 seconds, request interval is 0.15 seconds and each page has up to
four attempts per invocation. Retry delays grow exponentially with small random
jitter; `Retry-After` is respected. Configure these defaults in `config.py`.

Validation checks response identity, required fields, total, page length,
consecutive positions, product types and pagination. Missing total is a rejected
response, even with HTTP 200. A valid total of zero completes an empty search.
Returned store mismatches are retained as rejected evidence and never silently
assigned to the requested store. No hidden server configuration or internal
ground-truth function is used by the crawler.

Raw search response bodies, timings and errors are stored in `search_pages`.
Only accepted responses produce observations. Rejected attempts have quality
issues; a successful retry resolves issues for that page while retaining history.
A terminal page completes the job only if all observed positions match its total.
Exhausted retries leave the job incomplete, retain earlier pages and allow other
jobs to continue. The run finishes `partial` with exit code 1 if any job remains
incomplete; completed runs return 0. An interrupted CLI returns 130.

Some mock failures are persistent. Resuming cannot guarantee complete coverage;
future analytics must read completed jobs and expose the remaining coverage gaps.
Validation here is the collection gate; the reporting command below independently
checks saved evidence and calculates aggregate measurement coverage.

## Verification

The automated suite covers retries, rate limits, malformed responses, empty
searches, store mismatches, pagination, interruption recovery, duplicate protection
and transactional rollback when saving observations fails.

An optional live smoke test launches the supplied mock on a temporary port,
creates two search jobs in a temporary database, force-kills a crawler after its
first saved page, then resumes it in another process. It checks preserved rows,
completed jobs, duplicate positions, database integrity and foreign keys:

```powershell
.\.venv\Scripts\python.exe -m part2.tests.live_smoke
```

## Audit saved data and report coverage

Read the latest run without starting the server or modifying crawl data:

```powershell
.\.venv\Scripts\python.exe -m part2.main report
```

Select a run and save the complete report, including individual gaps, issue
history, trusted job IDs, consistency checks and grouped coverage:

```powershell
.\.venv\Scripts\python.exe -m part2.main report --run-id 1 --output .local/part2/final-coverage-report.json
```

Filter dates, city, store or keyword. Dates must be within the selected run:

```powershell
.\.venv\Scripts\python.exe -m part2.main report --run-id 1 --end-date 2026-11-10
.\.venv\Scripts\python.exe -m part2.main report --city Bengaluru --store-id S01 --keyword "protein bar"
```

Use `--format json` for machine-readable stdout. `--output` always saves JSON.
With no date filters, the report covers the run's entire planned date range,
including pending future jobs. Select an earlier end date to report only elapsed
collection dates. The report reads one run at a time and does not combine repeated
collections.

`checks/coverage.py` copies SQLite into an in-memory snapshot through the read-only
connection, then closes database connections. The audit does not change job state,
resolve issues, fetch API data or create a database if one is missing. The snapshot
is internally consistent while a crawler is writing. It uses memory proportional
to the database size; a larger deployment should use database-side aggregates or
a dedicated reporting snapshot.

Coverage is trusted completed searches / expected searches. A valid empty search
counts as completed. Pending, running, incomplete and failed jobs are missing
measurements. Completed jobs with inconsistent saved evidence or unresolved
blocking issues are excluded from trusted coverage and listed explicitly.
Resolved rejected attempts remain in history without reducing current coverage.

The report revalidates raw accepted responses and matches their product rows and
metadata to saved observations. It checks whole-search totals and positions,
terminal pages, request counters, duplicate jobs/pages/positions, the expected task
matrix, SQLite integrity and foreign keys. Partial observations are retained but
separated from trusted observations. Future analytics should use the report's
`trusted_job_ids` and expose coverage; report generation itself does not calculate
brand performance.

Task-matrix checking uses stores and keywords found anywhere in the selected
run's jobs. It can detect missing combinations, but cannot prove that an entire
store or keyword was not omitted from every job at creation. This limitation is
included in the report rather than hidden.

Report exit code 0 means the saved-data checks passed, even if coverage is below
100%. Code 2 means an integrity or consistency check failed; code 1 means an input
or database-read error. Read both the check outcome and coverage percentage: a
consistent partial collection is not complete coverage.

## Performance analytics

Calculate Peakfuel's visibility, competitors and observed stock without running
the mock server or changing the collection:

```powershell
.\.venv\Scripts\python.exe -m part2.main analytics
.\.venv\Scripts\python.exe -m part2.main analytics --run-id 1 --output .local/part2/analytics-report.json
```

The default period is the latest seven reporting days ending at the latest trusted
date within the filtered run, clipped to the run's start. If no trusted date is
available, use the requested run end and show unavailable measurements. Specify
both dates for reproducible reporting, including all 14 days when required:

```powershell
.\.venv\Scripts\python.exe -m part2.main analytics --run-id 1 --start-date 2026-11-01 --end-date 2026-11-14
.\.venv\Scripts\python.exe -m part2.main analytics --run-id 1 --start-date 2026-11-08 --end-date 2026-11-14 --city Bengaluru --keyword "protein bar" --format json
```

Use `--store-id` for one store and `--brand` to select a different focus brand.
Filters apply consistently across cards, daily trends, competitor results,
keyword/store breakdowns, stock observations and comparisons. Only one run is
read. Output percentages retain full precision; the text summary rounds them for
display. Missing denominators are JSON `null`, not zero. Coverage and integrity
have the same distinct meanings and exit codes as the coverage command.

### Dashboard and assistant interface

Import the shared function instead of duplicating formulas in a frontend or chat
implementation:

```python
from part2.analytics import build_analytics_report

report = build_analytics_report(
    run_id=1,
    start_date="2026-11-08",
    end_date="2026-11-14",
    city="Bengaluru",
    keyword="protein bar",
)
```

The returned JSON-compatible dictionary contains:

| Key | Content |
| --- | --- |
| `run`, `scope`, `generated_at` | Collection identity, filters, reporting dates and snapshot time |
| `coverage` | Expected/trusted searches, valid empty searches and measurement coverage |
| `visibility` | Overall, organic and sponsored shares with supporting weighted counts |
| `comparison` | Previous period, matched search counts, paired values and percentage-point changes |
| `trend` | One entry for every reporting date; missing values stay null |
| `competitors` | Brand shares and paired changes for each channel |
| `by_keyword`, `by_store` | Coverage, visibility, comparisons, organic leaders and priority index |
| `stock` | Observed availability, consistent count and conflict count |
| `stock_observations` | Product/store/day stock states, related keywords and supporting job IDs |
| `stock_issues` | Observed out-of-stock dates and conflicts, latest state and related searches |
| `investigations` | Up to three deterministic investigation candidates |
| `trusted_job_ids` | Supporting jobs for the current period |
| `quality` | Full filtered-run audit checks and gaps in the current period |
| `definitions`, `limitations` | Meanings and limits of the reported numbers |

The function copies SQLite once, audits accepted raw responses and observations,
then calculates all results from that same in-memory snapshot. Jobs with blocking
issues or inconsistent observations are excluded even if their stored status says
completed. A database integrity or foreign-key failure prevents analytics output.
Per-job anomalies remain visible in `quality.checks`; callers must surface the
quality state, not silently hide exclusions. The existing task-matrix inference
limitation still applies. Snapshot memory use is suitable for this exercise and
would need revisiting for larger nightly collections.

### Visibility formulas

Use positions 1–8, retaining out-of-stock appearances because visibility and
availability are separate measurements. For each channel:

```text
share = 100 × Σ(monthly_searches × focus-brand appearances)
              / Σ(monthly_searches × all-brand appearances)
```

Overall counts every first-screen slot; organic counts only organic slots and
sponsored counts only sponsored slots. Organic and sponsored percentages have
different denominators and must not be added. Keyword demand comes from the saved
job snapshot; stores and dates have equal weight otherwise. Zero search volume
contributes zero weight. A measured empty search adds to coverage but contributes
no slots. A brand with zero appearances and a nonzero denominator has a true 0%
share. With no denominator, its share is unavailable.

This measures weighted slot share, not actual impressions, sales or ad spending.
The code does not import the mock server or inspect its hidden scenario settings.

### Comparable periods

The preceding period has the same length as the selected period. If it extends
outside the run, the comparison is unavailable. Dates are paired by offset:
for November 8–14 versus November 1–7, November 8 pairs with November 1, etc.
A pair is retained only if the same store/keyword search is trusted on both dates.

Both comparison values use exactly those retained pairs. Their values can differ
from the headline current-period values, which use all current trusted searches.
Expose `current`, `previous`, `matched_pairs`, `expected_pairs` and
`paired_coverage_percent`. Share changes are percentage points, not percentage
changes. No matched pairs means unavailable comparison. Daily trends use each
day's trusted observations and display coverage; do not claim they have identical
coverage without inspecting those counts.

Keyword and store breakdowns use the same paired approach. Their priority index
is the positive decline in weighted organic brand-slot count on matched searches.
This is an index, not lost impressions. Leading organic competitor ties are
returned explicitly. A keyword's `monthly_searches` is populated when its saved
volume is consistent; `search_volume_snapshots` exposes all saved values.

### Observed stock

Use all accepted positions from trusted searches, including later pages. Deduplicate
by focus-brand product ID, requested store and reporting day across keywords.
Agreeing observations give an in-stock or out-of-stock state; disagreements give
a conflicting state. Availability is:

```text
100 × in-stock product/store/day observations / consistent observations
```

Conflicts are exposed separately and excluded from the denominator. This metric
is not search-volume weighted. Stock comparisons first use matched search jobs,
then match consistently observed product/store/day keys across the two periods.
The comparison exposes the number of product/store/day pairs. Products absent
from search are never assumed unavailable. Out-of-stock day counts describe only
observed dates, and the latest known state is included to avoid implying an old
issue remains current. Units available and full catalogue inventory are not known.

Investigation candidates prioritise keyword organic weighted-slot losses, followed
by a stock issue observed on at least two distinct measured days if room remains
in the three-item list. These are reproducible prompts for investigation, not
claims about causes or recommendations to change ad spend.

Tests cover hand-calculated weighted shares, separate ad denominators, competitor
totals, matched-period changes, exclusion of untrusted jobs, zero versus missing
data, first-screen boundaries, later-page stock observations, stock deduplication
and conflicts, filter consistency, collection isolation and read-only operation.
