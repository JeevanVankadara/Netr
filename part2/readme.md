# Part 2 QuickShelf pipeline

Database initialization and the resumable crawler are implemented. Dashboard,
analytics and AI assistant are not implemented yet.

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
Validation here is the collection gate; aggregate coverage reporting is future work.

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
