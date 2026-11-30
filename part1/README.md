# Zepto search crawler

Collects Zepto search results through direct API calls for three Bengaluru
addresses and ten keywords. Run all commands below in **PowerShell from the
repository root** (the folder containing `part1`).

**Submitted data:** [`output/results.csv`](output/results.csv) (8,756 rows covering all 30
address × keyword searches) and its run summary,
[`output/results_summary.json`](output/results_summary.json). The run status is
`complete`. New crawls still write to the git-ignored `public/zepto/` folder
described below.

## 1. Set up Python

Use Python 3.10 or newer. Run these commands once:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r part1\requirements.txt
```

No virtual environment activation is needed with the commands in this guide.

## 2. Import a browser session

Requests use the session headers, cookies and request metadata from one
successful browser product search. Import the copied request to supply these
details. Coordinates and store IDs are resolved automatically.

1. Sign in to Zepto in Chrome and open **DevTools > Network**.
2. Search for `protein bar`.
3. Select the successful **POST** request to
   `https://bff-gateway.zepto.com/user-search-service/api/v3/search`.
   Choose the first-page request with `mode: AUTOSUGGEST` that returns products,
   rather than a request that only returns typing suggestions.
4. Right-click it and select **Copy > Copy as cURL (bash)**.
5. While that request is still on your clipboard, run:

```powershell
Get-Clipboard -Raw | .\.venv\Scripts\python.exe part1\crawl_searches.py --import-stdin --configure-only
```

The importer reads the copied command as data; it does not execute cURL.
Use the bash format, even though the import command runs in PowerShell.
Session settings are saved locally in ignored `.local/zepto/session.json`.
Do not commit or share copied requests, cookies or session credentials.
Repeat this step when the session expires. A fresh import can still be rejected
because of authentication, request signatures or browser challenges.

## 3. Start a fresh crawl

```powershell
.\.venv\Scripts\python.exe part1\crawl_searches.py
```

The addresses and keywords are already defined in `part1/config.py`.

Addresses:

- Koramangala 5th Block, 560095
- Whitefield (ITPL Main Road), 560066
- Yelahanka New Town, 560064

Keywords: protein bar, peanut butter, greek yogurt, cold coffee, energy drink,
dark chocolate, muesli, ice cream, chips, paneer.

Every address is searched for every keyword, giving 30 combinations. Edit
`ADDRESSES` and `KEYWORDS` in `config.py` to change the inputs. The current
completion check expects 30 searches, so changing their count also requires
updating that check in `crawl_searches.py`.

Each fresh invocation starts a new collection and writes:

```text
public/zepto/<run timestamp>/results.csv
public/zepto/<run timestamp>/results_summary.json
```

The terminal prints the CSV path and completed-search count. A run is complete
only when all 30 searches reach the API's `hasReachedEnd: true` marker.
Failures retain collected rows, mark the run incomplete and return a nonzero
exit status. To stop manually, press `Ctrl+C`.

## 4. Resume an interrupted crawl

If the run stopped because of authentication, first repeat step 2 with a fresh
successful browser request. Then use the existing CSV path printed by the run:

```powershell
.\.venv\Scripts\python.exe part1\crawl_searches.py --resume "public/zepto/<run timestamp>/results.csv"
```
Replace `<run timestamp>` with the actual folder name. Completed searches are
skipped; partial searches continue after the last valid saved page. Resume checks
the CSV against its summary and creates local backups before appending. It keeps
the original delivery point, refreshes serving stores and rejects results that
would mix incompatible store contexts.

Keep the CSV, its summary and the original raw responses in
`.local/zepto/runs/`. These are required to resume. Existing rows and timestamps
are preserved, so a resumed CSV can span several collection times.

## Optional commands

Write a fresh run to a specific new filename:

```powershell
.\.venv\Scripts\python.exe part1\crawl_searches.py --output "public/my_run/results.csv"
```

Existing CSV files are not overwritten. Do not combine `--output` with `--resume`.

Import a HAR containing a successful product-search request instead of cURL:

```powershell
.\.venv\Scripts\python.exe part1\crawl_searches.py --har "C:\path\to\fresh.har" --configure-only
```

Increase the minimum interval between requests:

```powershell
.\.venv\Scripts\python.exe part1\crawl_searches.py --delay 15
```

List all available options:

```powershell
.\.venv\Scripts\python.exe part1\crawl_searches.py --help
```

## Location and search flow

1. Send each configured address to `/api/v1/maps/place/autocomplete/`.
2. Select the first returned suggestion and send its `place_id` to
   `/api/v1/maps/place/details/` to obtain latitude and longitude.
3. Send the coordinates to `/lms/api/v2/get_page` to resolve serving stores.
4. Add the resulting `store_id`, `storeid`, `store_ids`,
   `store_serviceability` and `store_etas` headers to the search request.
5. Collect main-grid products and follow `nextPageParams` until
   `hasReachedEnd: true`.

Coordinates and store IDs are resolved live. Returned product store IDs are
checked against the resolved stores. Sponsored main-grid cards are included;
separate banners and cross-sell carousels are excluded. Repeated product
occurrences are retained in cumulative main-grid order. Invalid counts,
non-advancing pagination and three consecutive repeated pages without an end
marker leave the search incomplete.

## Rate limits and session failures

Requests are spaced at least 10 seconds apart by default. Network failures and
HTTP 429/502/503/504 have up to three attempts. Short numeric `Retry-After`
values are respected; persistent 429s or longer/date-form cooldowns stop the run.
HTTP 401/403 or a detected browser challenge also stop collection. Review the
browser session manually, refresh it if needed, then resume. The crawler does
not automate login or challenge handling.

## Output fields and limitations

The CSV columns are:

```text
locality,keyword,position,product,brand,sponsored,price,in stock,units available,store_id,crawled_at
```

- `position` is the cumulative one-based order of main-grid products.
- `sponsored` is `yes` when `meta.tags` contains `SPONSORED`.
- Stock comes from `outOfStock`, independently of current delivery availability.
- Units available come from `availableQuantity`, not verified physical inventory.
- Missing price, brand, stock or quantity values remain blank.
- `crawled_at` is an ISO 8601 UTC timestamp.
- Prices retain raw `sellingPrice` units. Currency scaling is unverified; use
  `--price-divisor 100` only after confirming that the API values are in paise.
- All returned brands are retained; the assignment's focus brand still needs
  to be selected.

Raw responses and selected location details are stored in ignored
`.local/zepto/runs/`. Review and redact raw examples before sharing because they
can contain account or session information. Rows are flushed after each page.
Compare the selected delivery point, sample product order, sponsored markers
and price scale with the website before submission. Results can change during
collection, and session renewal remains manual for repeated daily runs.

## Code structure

| File | Responsibility |
| --- | --- |
| `crawl_searches.py` | Entry point, run summaries and resume coordination |
| `config.py` | Addresses, keywords, CSV columns, endpoints and paths |
| `session_config.py` | Import browser requests and store local session settings |
| `api_client.py` | HTTP sessions, request pacing, retries and JSON handling |
| `locations.py` | Address suggestions, coordinates and serving stores |
| `search.py` | Product extraction, validation and pagination |
| `storage.py` | CSV field mapping, raw response storage and timestamps |
