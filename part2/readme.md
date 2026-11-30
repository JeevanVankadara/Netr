# Part 2: QuickShelf pipeline for Peakfuel

This is an end-to-end pipeline for Peakfuel's brand manager. It covers the five
pieces the brief asks for, each feeding the next:

**Crawler → Storage → Checks → The page → Ask-box**

## What the brief asked for, and where it is

| Brief requirement | Where it is in this repo |
| --- | --- |
| **Crawler.** Get all the data. If it is stopped halfway and started again, it carries on from where it stopped. | `crawler/` and `python -m part2.main crawl`. Resume is covered in [Crawler](#1-crawler) |
| **Storage.** Put the crawl somewhere the rest of the system reads from. | SQLite at `part2/data/quickshelf.db`, with the schema in `models/`. See [Storage](#2-storage) |
| **Checks.** Before anything is shown, decide whether the data can be trusted, and say what was and wasn't measured. | `checks/coverage.py` and `python -m part2.main report`. See [Checks](#3-checks) |
| **The page.** The one page a brand manager opens every morning. | `dashboard_api.py` (API) and `frontend/` (React). See [The page](#4-the-page) |
| **Ask-box.** An AI chat assistant on the page that answers plain-English questions from our data, with a way to show its answers are right. | `assistant.py`, plus the "Ask your data" panel. See [Ask-box](#5-ask-box-ai-assistant) |
| Any stack, any AI model. **Read the model key from an environment variable.** | Gemini. The key is read only from `GEMINI_API_KEY`, and the model can be overridden with `GEMINI_MODEL` |
| A repo that **runs with the commands in this README**. | [How to run](#how-to-run) |
| README: **how to run it** | [How to run](#how-to-run) |
| README: **the main choices made, and why** | [Main choices and why](#main-choices-and-why) |
| README: **what was left out** | [What I left out](#what-i-left-out) |
| README: **what to change to run this every night for 40 stores × 150 keywords × 4 times a day** | [Running at 40 × 150 × 4 a day](#running-every-night-at-40-stores--150-keywords--4-times-a-day) |
| README: **where I disagreed with the AI's code** | [Where I disagreed with the AI's code](#where-i-disagreed-with-the-ais-code) |
| **AI chat logs** | Sent with the submission (see [AI chat logs](#ai-chat-logs)) |

## How to run

You need Windows PowerShell, Python 3.10+ and Node.js 18+. Run every command from
the repository root unless a step says otherwise.

**1. Install.** The backend needs only SQLAlchemy; everything else uses the
standard library.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r part2\requirements.txt
.\.venv\Scripts\python.exe -m part2.main
```

The last command creates `part2/data/quickshelf.db` and its tables. It is safe
to run again.

**2. Start the mock platform.** Use terminal 1 and leave it running.

```powershell
.\.venv\Scripts\python.exe Quick_Shelf\quickshelf_mock.py
```

**3. Crawl.** Use terminal 2. You can stop it with Ctrl+C or kill it at any
point. Running the same command again resumes the run.

```powershell
.\.venv\Scripts\python.exe -m part2.main crawl
```

**4. Check the data, and print the numbers in the terminal (optional).**

```powershell
.\.venv\Scripts\python.exe -m part2.main report
.\.venv\Scripts\python.exe -m part2.main analytics
```

**5. Start the dashboard API with the model key.** Use terminal 3.

```powershell
$env:GEMINI_API_KEY = "<your key>"
.\.venv\Scripts\python.exe -m part2.dashboard_api
```

This serves `http://127.0.0.1:8766`. Without a key the dashboard still works,
and the ask-box replies that the key is missing.

**6. Start the page.** Use terminal 4.

```powershell
cd part2\frontend
npm install
npm run dev
```

Open the URL Vite prints. The dev server forwards `/api` to the dashboard API.
The ask-box opens from the "Ask your data" button.

## 1. Crawler

- **Scope.** The crawler covers every store and keyword returned by
  `/v1/stores` and `/v1/keywords`, for November 1–14, 2026. Each
  *job* is one store × keyword × day. The run, stores, keywords and every job are
  saved before any page is fetched.
- **Stop and restart.** Run `crawl` again to resume the latest unfinished run
  that has the same API URL and dates. Completed jobs are skipped. A partly
  collected job restarts at its first missing page. Jobs left "running" by a
  force-kill are recovered. Each accepted page, its product rows and the
  progress checkpoint are committed in one transaction, so a kill can never
  leave half a page saved.

  ```powershell
  .\.venv\Scripts\python.exe -m part2.main crawl --resume 1   # revisit a specific run
  .\.venv\Scripts\python.exe -m part2.main crawl --fresh      # force a new run
  .\.venv\Scripts\python.exe -m part2.main crawl --start-date 2026-11-05 --end-date 2026-11-05 --database part2/data/sample.db
  ```

- **Misbehaviour handling.** Requests time out after 12 s and are spaced
  0.15 s apart. Each page gets up to 4 attempts, with exponential backoff, a
  little jitter and respect for `Retry-After`. Permanent client errors are not
  retried. These defaults live in `config.py`.
- **Validation.** Each response is checked before it is accepted: response
  identity, required fields, `total`, page length, consecutive positions,
  product types and pagination. A missing `total` is a rejection even with
  HTTP 200. A valid total of zero is a measured empty search. A response for a
  different store than the one requested is kept as rejected evidence and is
  never filed under the requested store.
- **Failures don't stop the run.** If a job runs out of retries, it stays
  incomplete with its earlier pages kept, and the other jobs continue. The run
  then finishes `partial` with exit code 1. A completed run exits 0, and an
  interrupted one exits 130. The crawler never uses the mock's hidden settings
  or its ground truth.

## 2. Storage

SQLite, with the schema defined once in SQLAlchemy models (`models/`). It has
seven tables: `stores`, `keywords`, `crawl_runs`, `search_jobs`, `search_pages`
(every attempt with its raw response body, timing and error), `search_results`
(observations) and `quality_issues`. Foreign keys are enforced and lock waits are 30 s. Only
accepted pages produce observations. Rejected attempts stay in history as
evidence.

## 3. Checks

`python -m part2.main report` audits the saved data, read-only, before anything
is shown:

- It re-validates every accepted raw response and matches its product rows to
  the saved observations. It checks totals, positions, terminal pages, request
  counters, duplicate jobs, pages and positions, the expected store × keyword ×
  day matrix, SQLite integrity and foreign keys.
- **Coverage** = trusted completed searches ÷ expected searches. Pending,
  failed and incomplete searches count as *not measured* and are listed
  individually, so they are never shown as zero. Completed jobs with
  inconsistent evidence or unresolved blocking issues are excluded and listed.
- Exit code 0 means the checks passed, even if coverage is below 100%. Exit
  code 2 means an integrity check failed. Read both the check result and the
  coverage figure.

```powershell
.\.venv\Scripts\python.exe -m part2.main report --run-id 1 --output .local/part2/coverage.json
.\.venv\Scripts\python.exe -m part2.main report --city Bengaluru --store-id S01 --keyword "protein bar"
```

The analytics, the page and the ask-box all read only the jobs this audit
trusts, and they show coverage next to every number.

## Analytics (shared by the page, the CLI and the ask-box)

`build_analytics_report()` in `analytics/report.py` is the single source of every
number shown.

- **Visibility (first screen = positions 1–8).**
  `share = 100 × Σ(monthly_searches × Peakfuel slots) / Σ(monthly_searches × all slots)`.
  It is weighted by search volume, so big searches count more. It is computed
  separately for **overall**, **organic** (owned) and **sponsored** (rented)
  slots. Organic and sponsored have different denominators and are never added.
- **Week-on-week change.** The comparison uses the preceding period of the same
  length, with each store/keyword/day paired by offset. Only searches trusted on
  both sides count. Changes are reported in percentage points, along with the
  number of matched pairs.
- **Competitors.** Every brand's share by channel, with its change. Breakdowns
  by keyword and by store show the leading organic competitor and a priority
  index, the weighted organic slot loss.
- **Stock.** Observed in-stock and out-of-stock states per product × store ×
  day, taken from all pages of trusted searches. Conflicting observations are
  shown separately. Products that don't appear in a search are never assumed
  out of stock.
- **Missing vs zero.** If there is no denominator, the value is `null` and the
  page shows "not measured", not 0.

```powershell
.\.venv\Scripts\python.exe -m part2.main analytics --run-id 1 --start-date 2026-11-08 --end-date 2026-11-14 --city Bengaluru --keyword "protein bar"
```

## 4. The page

It is one page built around the brand manager's morning questions:

- How visible were we, and is it going up or down?
- Where did we lose ground?
- Is it a competitor, our ads or stock?
- Is anything out of stock?

The page has these panels:

- **Visibility trend:** daily first-screen share by channel, with coverage.
- **Competitor comparison:** who gained or lost share.
- **Where we lost ground:** keywords and stores, sorted by lost weighted
  exposure on matched searches.
- **Stock issues:** observed out-of-stock products.
- **Priority investigations:** up to three, chosen by rule.

Filters for dates, city, store and keyword apply to everything on the page. A
Data quality view lists unmeasured and rejected searches, with their raw
responses.

`dashboard_api.py` serves the collection from `/api/dashboard`, with each job
marked trusted or blocked by the audit. The page applies the same formulas
(volume-weighted first-screen share by channel, matched-pair comparisons and
deduplicated stock) in `frontend/src/lib/analytics.ts`.

## 5. Ask-box (AI assistant)

The brand manager types a question such as *"how did we do on protein bar this
week?"*. `assistant.py` answers it as follows:

1. Gemini gets six **tools**: `get_performance`, `get_breakdown` (per keyword or
   store), `get_competitors`, `get_daily_trend`, `get_stock` and
   `get_data_gaps`. Each accepts optional dates, city, store and keyword, and
   calls `build_analytics_report`, the same audited function behind the page.
   Filters the model leaves out default to the page's current selection.
2. The model **never calculates a metric, writes SQL or sees raw rows**. It only
   picks the tool and filters, then writes the sentence. Unknown stores or
   keywords, and dates outside the crawl, come back to the model as errors
   listing what exists, so it can say what is available.
3. If the collection fails its integrity checks, the assistant refuses to
   answer.
4. The last six chat turns are sent along, so follow-ups like "and in
   Whitefield?" work.

**How we know its answers are right**

- **The numbers come from the audited analytics code.** The ask-box quotes
  `build_analytics_report`, the same function behind the `analytics` CLI, so any
  answer can be reproduced with that command and the same filters.
- **Every answer is checked.** Every number and date in the reply must appear
  in a tool result, the question or the run context. Display rounding is
  allowed; a number the model made up or calculated itself is not. On a failed
  check, the model gets one chance to rewrite. If it fails again, the answer is
  shown with a warning listing the unchecked numbers.
- **Evidence is shown with every answer.** "Show calculation evidence" lists
  each tool call, the filters and dates it used, and its full result. A reader
  can check any number against the page or the `analytics` CLI.
- **It stays inside what was measured.** Coverage is stated in answers, and
  "not measured" is never written as 0. The assistant says plainly that sales,
  impressions, ad spend and units aren't in the data. It describes observed
  changes and points to evidence worth checking, but doesn't claim causes.

**Limits.** The check proves a number exists in the evidence, not that it is
the right number for the question. For example, quoting sponsored share when
organic was asked would pass. The visible evidence is what lets a reader catch
that. Each tool call rebuilds the audited snapshot, which takes about 0.5–1 s.

## Main choices and why

- **Validate at the gate and audit again before display.** A number the manager
  can't trust is worse than no number. Rejected responses are kept as evidence
  rather than dropped, so every gap can be explained.
- **The checkpoint and the data commit in one transaction.** This is what makes
  kill-and-restart safe. Every accepted page has its rows saved, and no page is
  saved twice.
- **Jobs are planned up front as store × keyword × day.** Coverage is then just
  a question of which planned jobs were measured, and resume needs no
  rediscovery.
- **SQLite.** It needs no setup for a reviewer and supports transactions and
  foreign keys. The schema is in SQLAlchemy, so moving to Postgres is a
  configuration change.
- **Volume-weighted share, with organic and sponsored kept apart.** This follows
  the background notes. Big searches matter more, and a combined number hides
  rented visibility.
- **Matched-pair comparisons.** A week-on-week change only compares searches
  measured in both weeks, so a coverage gap can't look like a loss.
- **One analytics function for the CLI and the ask-box.** The page applies the
  same definitions in TypeScript so filters respond instantly in the browser.
- **The ask-box uses tool-calling, not text-to-SQL.** The model chooses; the
  code computes. Answers are number-checked and show their evidence.
- **Few dependencies.** SQLAlchemy is the only Python package. HTTP calls,
  including Gemini, use the standard library.

## What I left out

- Sales, impressions, revenue, ad spend and units available. QuickShelf doesn't
  expose them, so no number pretends to measure them.
- Causal attribution. The page and the ask-box show co-occurring evidence
  (competitor gains, sponsored share, out-of-stock days) but don't claim why
  something moved.
- Concurrent crawler workers. A database uses one crawler process at a time,
  with no worker leases.
- Scheduling, alerting, authentication and deployment of the dashboard.
- Combining several collections into one view. Each report reads one run.
- Schema migrations. Initialization creates missing tables but doesn't alter
  existing ones.

## Running every night at 40 stores × 150 keywords × 4 times a day

That is 24,000 searches per crawl and 96,000 a day, each one at least one page.
At the current 0.15 s spacing, a single process spends over an hour per crawl
just waiting between requests, before latency and retries. The setup also
re-audits everything in memory. What I'd change:

- **Postgres instead of SQLite.** Partition by run and date, keep raw response
  bodies compressed in object storage with only a pointer in the database, and
  add indexes on (run, store, keyword, date).
- **A job queue with leases** (for example `SELECT … FOR UPDATE SKIP LOCKED`, or
  SQS/Redis). Many workers would run in parallel and an expired lease would be
  retried. The rate limit would become a shared per-platform token bucket. Each
  of the 4 daily crawls would be its own run on a scheduler (cron/Airflow), with
  a deadline so a slow crawl can't overlap the next one.
- **Incremental checks and analytics.** Each job would be audited when it
  completes, and per job/day aggregates (weighted slots by brand and channel,
  stock states) written to summary tables. The page and the ask-box would read
  those aggregates instead of rebuilding a snapshot on every request.
- **Monitoring.** Alert when coverage, the rejection rate or a store's response
  pattern drops below normal, and when a run misses its deadline.
- **Ask-box.** Cache tool results per scope and use the summary tables. Run a
  fixed set of questions against each new collection and flag answers that fail
  the number check.

## Where I disagreed with the AI's code

- **Ask-box design.** The AI's first version had Gemini write SQL against a
  flattened copy of the report, orchestrated with langgraph. It was well
  sandboxed but had several problems:
  - The model had to guess what flattened column names meant.
  - It could only see the dashboard's current filters.
  - An empty section (for example, no stock issues) produced a missing table
    and a generic error instead of "none observed".
  - Nothing checked the numbers it wrote.

  I replaced it with typed tools over the shared analytics function, the
  answer number check and visible evidence, and removed the langgraph
  dependency.

## AI chat logs

The AI chat logs used to build this are sent along with the submission, as the
brief asks.
