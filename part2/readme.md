# Part 2: QuickShelf pipeline for Peakfuel

This is the pipeline I built for Peakfuel's brand manager. There are five
pieces, and each one feeds the next:

**crawler → storage → checks → the page → ask-box**

Here's where each piece lives:

- **Crawler:** `crawler/`, run with `python -m part2.main crawl`. You can kill
  it at any point and it picks up where it left off.
- **Storage:** a SQLite database at `part2/data/quickshelf.db`. The schema is
  in `models/`.
- **Checks:** `checks/coverage.py`, run with `python -m part2.main report`.
- **The page:** `dashboard_api.py` is the backend and `frontend/` is the React
  app.
- **Ask-box:** `assistant.py`, plus the "Ask your data" panel on the page. It
  uses Gemini and reads the key from the `GEMINI_API_KEY` environment variable.

## How to run it

You'll need Windows PowerShell, Python 3.10+ and Node.js 18+. Run everything
from the repository root unless a step says otherwise.

**1. Install and set up the database.** The backend only needs SQLAlchemy.
Everything else, including the Gemini calls, uses the standard library.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r part2\requirements.txt
.\.venv\Scripts\python.exe -m part2.main
```

The last command creates `part2/data/quickshelf.db` and its tables. Running it
again is harmless.

**2. Start the mock platform** in its own terminal and leave it running.

```powershell
.\.venv\Scripts\python.exe Quick_Shelf\quickshelf_mock.py
```

**3. Crawl** in a second terminal. Stop it with Ctrl+C, or kill the process
outright. When you run the same command again, it carries on from where it
stopped.

```powershell
.\.venv\Scripts\python.exe -m part2.main crawl
```

**4. (Optional) Look at the data quality and the numbers in the terminal.**

```powershell
.\.venv\Scripts\python.exe -m part2.main report
.\.venv\Scripts\python.exe -m part2.main analytics
```

**5. Start the dashboard API** in a third terminal, with your Gemini key.

```powershell
$env:GEMINI_API_KEY = "<your key>"
.\.venv\Scripts\python.exe -m part2.dashboard_api
```

It listens on `http://127.0.0.1:8766`. If you leave the key out, the dashboard
still works, and the ask-box just tells you the key is missing. You can switch
models with `GEMINI_MODEL` if you want.

**6. Start the page** in a fourth terminal.

```powershell
cd part2\frontend
npm install
npm run dev
```

Open the URL that Vite prints. The ask-box opens from the "Ask your data" button.

## 1. Crawler

The crawler asks the mock API for its stores and keywords. It then plans one
job for every store × keyword × day from November 1 to 14, 2026. The run and
all of its jobs are saved before a single search page is fetched, so the
database always knows what was *supposed* to be collected.

**Stopping and restarting.** Running `crawl` again picks up the latest
unfinished run with the same API URL and dates:

- Finished jobs are skipped.
- A half-done job restarts at its first missing page.
- Jobs that were mid-flight when the process was killed get recovered.

Each accepted page is saved in one transaction together with its product rows
and the progress marker. A kill can therefore never leave half a page behind,
or save the same page twice.

```powershell
.\.venv\Scripts\python.exe -m part2.main crawl --resume 1   # go back to a specific run
.\.venv\Scripts\python.exe -m part2.main crawl --fresh      # start a new run anyway
.\.venv\Scripts\python.exe -m part2.main crawl --start-date 2026-11-05 --end-date 2026-11-05 --database part2/data/sample.db
```

**Dealing with a misbehaving API.**

- **Timing:** requests time out after 12 seconds and go out at least 0.15
  seconds apart.
- **Retries:** each page gets up to four tries, with exponential backoff and a
  bit of jitter. `Retry-After` is honoured.
- **Errors that won't change:** permanent client errors aren't retried.

All of these settings live in `config.py`.

**What gets accepted.** Every response is checked before it's accepted:

- It must be for the search we asked for.
- It must have all the required fields and a `total`.
- The page length must be right, positions must be consecutive, and pagination
  must add up.

A response that's missing `total` is rejected, even with an HTTP 200. A
response with a valid total of zero counts as a real, measured empty search. If
the API returns a different store from the one requested, that response is kept
as rejected evidence rather than quietly filed under the store we asked for.

**When things fail.** If a job runs out of retries, it stays incomplete, with
its earlier pages kept, and the rest of the run carries on.

| Outcome | Run status | Exit code |
| --- | --- | --- |
| Every job finished | complete | 0 |
| Some jobs left incomplete | `partial` | 1 |
| Interrupted with Ctrl+C | — | 130 |

The crawler never peeks at the mock's hidden settings or its ground truth.

## 2. Storage

Storage is SQLite, with the schema defined once in SQLAlchemy (`models/`). There
are seven tables:

- `stores`
- `keywords`
- `crawl_runs`
- `search_jobs`
- `search_pages`: every attempt, with its raw response body, timing and error.
- `search_results`: the product observations.
- `quality_issues`

Foreign keys are enforced. Only accepted pages produce product rows, and
rejected attempts stay in the history so every gap can be explained later.

## 3. Checks

Before anything is shown, `python -m part2.main report` audits what was saved.
It's read-only and doesn't need the mock server running. It does three things.

**Re-checks the saved data.** It re-validates every accepted raw response and
matches it against the saved product rows. It also looks for:

- totals and positions that don't add up
- missing last pages
- duplicate jobs, pages or positions
- gaps in the store × keyword × day grid
- SQLite integrity or foreign-key problems

**Works out coverage.** Coverage is the number of trusted, completed searches
divided by the number of expected searches.

- Anything pending, failed or incomplete counts as *not measured* and is listed
  one by one. It's never shown as zero.
- Completed jobs with inconsistent evidence are left out of coverage and listed.

**Reports the result.** Exit code 0 means the checks passed, even when coverage
is below 100%. Exit code 2 means something is actually wrong with the data. It's
worth looking at both the result and the coverage figure.

```powershell
.\.venv\Scripts\python.exe -m part2.main report --run-id 1 --output .local/part2/coverage.json
.\.venv\Scripts\python.exe -m part2.main report --city Bengaluru --store-id S01 --keyword "protein bar"
```

Everything downstream reads only the jobs this audit trusts, and shows coverage
next to its numbers.

## The numbers

`build_analytics_report()` in `analytics/report.py` calculates every metric. The
`analytics` command and the ask-box both use it.

**Visibility.** This is Peakfuel's share of the first screen, positions 1–8:

```text
share = 100 × Σ(monthly_searches × Peakfuel slots) / Σ(monthly_searches × all slots)
```

- It's weighted by monthly search volume, so losing "protein bar" hurts far
  more than losing "matcha powder".
- It's worked out separately for overall, organic (earned) and sponsored (paid)
  slots.
- Organic and sponsored have different denominators, so they're never added
  together.

**Week-on-week change.** This compares the current period with the period of
the same length just before it.

- Each store/keyword/day is paired with the same store/keyword on the matching
  day before.
- Only pairs that were trusted on both sides count, so a gap in the data can't
  show up as a loss.
- Changes are given in percentage points, with the number of matched pairs.

**Competitors.** You get every brand's share by channel, and how it changed.
The per-keyword and per-store breakdowns also show:

- which competitor leads organic results
- a priority index: how much weighted organic exposure was lost

**Stock.** This is what was actually observed for each product, in each store,
on each day. It draws on every page of every trusted search.

- When observations conflict, they're shown separately.
- A product that simply didn't appear in a search is never assumed to be out of
  stock.

**Not measured vs. zero.** If there's nothing to divide by, the value is
`null`, and the page says "not measured" rather than showing 0.

```powershell
.\.venv\Scripts\python.exe -m part2.main analytics --run-id 1 --start-date 2026-11-08 --end-date 2026-11-14 --city Bengaluru --keyword "protein bar"
```

## 4. The page

I designed the page around the questions a brand manager asks every morning:

- How visible were we, and is it going up or down?
- Where did we lose ground?
- Was it a competitor, our ads, or stock?
- Is anything out of stock?

It has five panels:

- **Visibility trend:** daily share by channel, with coverage.
- **Competitor comparison:** who gained or lost share.
- **Where we lost ground:** the keywords and stores where we lost the most,
  weighted by search volume.
- **Stock issues:** products seen out of stock.
- **Priority investigations:** up to three things worth looking into first.

The date, city, store and keyword filters apply to the whole page. A separate
Data quality view lists every search that wasn't measured or was rejected, with
its raw response.

`dashboard_api.py` serves the collection, with each job marked trusted or
blocked by the audit. The page recomputes the same metrics in the browser
(`frontend/src/lib/analytics.ts`), so the filters update straight away.

## 5. Ask-box

The brand manager types a question in plain English, like *"how did we do on
protein bar this week?"*, and the assistant answers it from our data.

**How it works.** I gave Gemini six tools to call:

| Tool | What it returns |
| --- | --- |
| `get_performance` | The headline numbers for the scope |
| `get_breakdown` | Per keyword or per store |
| `get_competitors` | Every brand's share and change |
| `get_daily_trend` | Day-by-day share and coverage |
| `get_stock` | Observed stock and stock issues |
| `get_data_gaps` | What wasn't measured |

Every tool accepts optional dates, city, store and keyword, and runs
`build_analytics_report` underneath. Gemini picks which tool to call and with
which filters, then writes the reply. It never works out a number itself, never
writes SQL, and never sees the raw crawl data.

**Handling the edges.**

- **Filters:** any filter Gemini leaves out falls back to whatever is selected
  on the page.
- **Unknown names or dates:** if it asks for a store or keyword that doesn't
  exist, or a date outside the crawl, it gets an error back listing what does
  exist, so it can tell the manager what's available.
- **Bad data:** if the data fails its integrity checks, the assistant won't
  answer at all.
- **Follow-ups:** the last few messages are sent along, so a question like "and
  in Whitefield?" works.

**How I know the answers are right.**

- **The numbers come from the same code as the CLI.** Any answer can be
  reproduced by running the `analytics` command with the same filters.
- **Every answer is checked before it's shown.** Each number and date in the
  reply has to appear in what the tools returned. Rounding is fine; a number
  the model made up or calculated on its own isn't. If the check fails, the
  model gets one chance to rewrite. If it still fails, the answer is shown with
  a warning listing the numbers that couldn't be confirmed.
- **The evidence is right there.** Under each answer, "Show calculation
  evidence" lists every tool call, the filters and dates it used, and what it
  returned.
- **It stays honest about what was measured.** Answers mention coverage, and
  "not measured" is never written as zero. The data doesn't include sales,
  impressions, ad spend or units, so the assistant says that plainly if asked.
  It describes what changed and points to things worth checking, but it
  doesn't claim to know *why* something moved.

**Limits.** The check proves that a number exists in the evidence, not that
it's the right number for the question. For example, quoting sponsored share
when organic was asked would still pass. That's why the evidence is shown
alongside every answer. Each tool call also rebuilds the audited snapshot,
which takes about half a second to a second.

## Main choices and why

- **Check at the door, and again before showing anything.** A number the
  manager can't trust is worse than no number. I kept rejected responses
  instead of throwing them away, so every gap has an explanation.
- **Save the page and the progress marker together.** That one decision is
  what makes kill-and-restart safe: no lost pages and no duplicates.
- **Plan every job up front.** Once all store × keyword × day jobs exist in the
  database, coverage is just "which planned jobs got measured". Resuming
  doesn't need to rediscover anything either.
- **SQLite for now.** A reviewer needs no setup, and it still gives me
  transactions and foreign keys. Because the schema is in SQLAlchemy, moving to
  Postgres later is mostly a config change.
- **Weight by search volume and keep organic apart from sponsored.** That's how
  a brand manager actually thinks about it. Big searches matter more, and a
  single combined number hides how much visibility is being paid for.
- **Compare like with like.** Week-on-week numbers only use searches measured
  in both weeks, so missing data never looks like a drop.
- **Let the AI choose, and let the code calculate.** The ask-box picks tools;
  the numbers come from tested analytics code, get checked, and come with their
  evidence.
- **Keep dependencies small.** SQLAlchemy is the only Python package. HTTP
  calls, including the Gemini calls, use the standard library.

## What I left out

- **Sales, impressions, revenue, ad spend and units available.** QuickShelf
  doesn't provide them, so I don't pretend to measure them.
- **Explaining causes.** The page and the ask-box show what happened alongside
  related evidence, like a competitor gaining or stock running out, but they
  don't claim to know why.
- **Running several crawler workers at once.** It's one crawler process per
  database for now.
- **Scheduling, alerts, login and deployment** for the dashboard.
- **Combining several crawl runs into one view.** Each report reads a single
  run.
- **Database migrations.** Setup creates missing tables but doesn't change
  existing ones.

## Running this every night for 40 stores × 150 keywords × 4 times a day

That's 24,000 searches per crawl and 96,000 a day, and each search is at least
one page. A single process at today's 0.15-second spacing would spend more than
an hour per crawl just waiting between requests, before counting response time
and retries. On top of that, the checks and analytics currently re-read
everything in memory on every request. Here's what I'd change:

- **Move to Postgres.** I'd partition by run and date and index on (run, store,
  keyword, date). Raw response bodies would go, compressed, into object
  storage, with only a pointer kept in the database.
- **Use a proper job queue with leases.** That could be
  `SELECT … FOR UPDATE SKIP LOCKED`, SQS or Redis. Many workers could then
  crawl in parallel, and a job whose worker dies would be picked up again.
- **Rate-limit across workers.** The rate limit would become a token bucket
  shared by all workers for each platform.
- **Schedule the four daily crawls.** Each would be its own run, kicked off by
  cron or Airflow, with a deadline so a slow crawl can't run into the next one.
- **Do the checks and analytics as jobs finish.** Each job would be audited
  when it completes, and its daily totals written to summary tables: weighted
  slots by brand and channel, plus stock states. The page and the ask-box would
  read those totals instead of rebuilding everything on each request.
- **Add monitoring.** I'd alert when coverage, the rejection rate, or a store's
  usual response pattern drops, and when a run misses its deadline.
- **Speed up and test the ask-box.** It would cache tool results and read from
  the summary tables. A fixed set of questions would run against every new
  crawl, flagging any answer that fails the number check.
