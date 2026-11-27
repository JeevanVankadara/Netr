# Part 1: complete Zepto search collection

`crawl_searches.py` is the entry point. Responsibilities are separated into:

| File | Responsibility |
| --- | --- |
| `config.py` | Assignment addresses, keywords, CSV columns, endpoints, and paths |
| `api_client.py` | HTTP session, pacing, retries, headers, and JSON responses |
| `session_config.py` | Import copied browser requests/HAR and save local credentials |
| `locations.py` | Address → first suggestion → coordinates → serving store IDs |
| `search.py` | Product search, extraction, validation, and complete pagination |
| `storage.py` | CSV field mapping, raw JSON storage, and timestamps |
| `crawl_searches.py` | Run all address/keyword combinations into one fresh CSV |

There is no top-50 logic or dependency on the removed `first_search.py`.
Module boundaries do not change the direct API flow or assignment requirements.

## What it collects

For each exact address in the assignment, it searches all ten keywords:

1. Koramangala 5th Block, 560095
2. Whitefield (ITPL Main Road), 560066
3. Yelahanka New Town, 560064

Keywords: protein bar, peanut butter, greek yogurt, cold coffee, energy drink,
dark chocolate, muesli, ice cream, chips, paneer.

For each address, the script selects the first live Zepto autocomplete suggestion,
fetches its coordinates, and resolves serving stores using the location API.
Coordinates and store IDs are not hardcoded. It then collects every main-grid
result on every search page. Sponsored grid cards are included; separate banners
and cross-sell carousels have no main-grid rank and are excluded. Repeated products
at different positions are retained.

A search finishes only when the API returns `hasReachedEnd: true`. Otherwise the
collector follows the returned `nextPageParams`. Missing/non-advancing pagination,
inconsistent counts or pagination that does not advance make the search
incomplete, rather than being treated as the last page. API position metadata
can reset on later pages; CSV positions follow cumulative returned main-grid
order. Repeated occurrences are retained and warned about. Three consecutive
repeated page contents without an end marker stop a possible infinite loop. The public run summary
records the last page and `last_has_reached_end` evidence for each search.

## Fresh credentials without another HAR export

Only **one fresh successful product-search request** is needed to supply browser
session credentials. You do not provide coordinates, store IDs, or separate
location requests. The crawler builds the already discovered autocomplete,
place-details, and location requests using that session, then calls them live.

1. Sign in to Zepto in Chrome and open DevTools → Network.
2. Search `protein bar`.
3. Find `/user-search-service/api/v3/search`: choose the first-page
   `AUTOSUGGEST` request returning products, not typing suggestions.
4. Right-click → Copy → Copy as cURL. Choose **bash** if shell choices appear.
5. Import that copied request once:

```powershell
Get-Clipboard -Raw | .\.venv\Scripts\python.exe part1\crawl_searches.py --import-stdin --configure-only
```

This imports the clipboard as data; it never executes the copied cURL command.
The parser supports ordinary copied cURL bash output, not cmd/PowerShell commands
or arbitrary shell programs. Session templates are saved in ignored
`.local/zepto/session.json`; credentials are not printed or included in public CSVs.
Fresh templates are not a guarantee against challenges or expired signatures.

A fresh HAR containing the successful product search can optionally be used instead:

```powershell
.\.venv\Scripts\python.exe part1\crawl_searches.py --har "C:\path\to\fresh.har" --configure-only
```

Do not upload credentials or paste copied requests into chat or tracked files.

## Run from the repository root

If dependencies are not already installed:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r part1\requirements.txt
```

After importing fresh credentials:

```powershell
.\.venv\Scripts\python.exe part1\crawl_searches.py
```

By default each invocation starts from scratch, without reusing old CSV rows or
pages, and refuses to overwrite an existing CSV. The default output is:

```text
public/zepto/<run timestamp>/results.csv
public/zepto/<run timestamp>/results_summary.json
```

One CSV contains every collected product occurrence across all 30 searches.
The CSV has exactly these columns:

```text
locality,keyword,position,product,brand,sponsored,price,in stock,units available,store_id,crawled_at
```

Choose a different new filename if desired:

```powershell
.\.venv\Scripts\python.exe part1\crawl_searches.py --output "public/my_run/results.csv"
```

To finish an interrupted run after importing a fresh search session, resume its
existing CSV instead:

```powershell
.\.venv\Scripts\python.exe part1\crawl_searches.py --resume "public/zepto/20261127T093646461042Z/results.csv"
```

Resume verifies the CSV against its summary and creates local backups before
appending. Completed searches are skipped. For partial searches it retains the
saved delivery point, refreshes the serving stores through the location API,
and requests the next page after the last valid saved page. Existing rows and
timestamps are preserved. A change in serving stores marks that search incomplete instead of silently
mixing incompatible results. Rank resets and repeated occurrences are recorded
as warnings; collection continues while pagination advances. Raw
responses for resumed attempts are saved separately. The original raw responses
and summary are required; deleting them removes the ability to resume. Collection
times can span sessions, so the combined CSV is not a single-time stock snapshot.

The existing CSVs under `part1/private/` are preserved. Raw responses and selected
location details for new runs are saved under ignored `.local/zepto/runs/` for
validation. Review and redact raw examples before sharing, since API JSON can
include account/session fields.

## Field mapping and limitations

Positions are the cumulative one-based order of returned main-grid cards across
all collected pages. Original API position metadata remains in the raw responses. `sponsored` is `yes`
when the observed `meta.tags` contains `SPONSORED`. Stock comes from `outOfStock`,
independently of whether delivery is currently available. Quantity uses
`availableQuantity` as exposed, not a verified physical stock count. Each row's
store ID is validated against the stores serving the selected address. Missing
price, brand, stock, or quantity values are blank. `crawled_at` is ISO 8601 UTC.

Price defaults to raw `sellingPrice` units; currency scaling has not been
independently verified against the website. Only after confirming paise, use
`--price-divisor 100` to output rupees. The summary records the selected divisor.
All returned brands are retained to preserve search ordering; the final focus
brand from the assignment has not been selected.

The collector spaces requests by at least 10 seconds. Network failures and
429/502/503/504 responses have bounded retries; short numeric Retry-After values
are respected. Persistent 429s, authentication errors, and browser challenges
stop the run. Session renewal is manual, and no browser is automated by the
collector. Rows are flushed after each page. A failed or interrupted run retains
its rows but is marked incomplete and exits with a nonzero status. A run is
complete only if all 30 searches reached `hasReachedEnd: true`.

The selected address suggestion, stock, prices, ranking, and reported totals may
change during a run. The crawler selects the first suggestion returned for the full assignment address,
without asking you to supply a map point. Browser comparisons of the selected delivery point, price scale, sponsored
markers, and a sample of products remain necessary before submission.
