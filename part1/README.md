# Part 1: Zepto search collection

`first_search.py` provides the reusable address, store, search, and product
extraction functions. It can also run a single search interactively.
`crawl_searches.py` imports those functions and runs the 10 assignment keywords
for all 3 assignment addresses. These are 30 searches, each potentially spanning
multiple API pages; each CSV row is a product occurrence in a search grid.

## Run

From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r part1\requirements.txt
.\.venv\Scripts\python.exe part1\crawl_searches.py --har "C:\Users\jeeva\Downloads\www.zepto.com3.har"
```

A new timestamped directory under `part1/private/` contains:

- `results.csv`: the exact requested columns.
- `summary.json`: resolved address suggestions, price-unit setting, per-search
  status, page/row counts, and errors. A run is complete only if all 30 searches
  reached the API's end marker.
- `raw/address_N/`: address suggestions, place details, selected address,
  store-serviceability response, and every search page organized by keyword.

On a new run the script chooses the first **live** address suggestion for each exact assignment
address, following the requested rule. Suggestions retain the captured
user-location bias, so rankings may change between sessions. Inspect the saved
selection before comparing the website. No coordinates or store IDs are hardcoded.

For one search, use `first_search.py --har "..." --address 1 --keyword "peanut butter"`.
Omit `--address` to see choices 1, 2, and 3.

## CSV interpretation

Columns: `locality, keyword, position, product, brand, sponsored, price, in stock,
units available, store_id, crawled_at`.

- Position is the API's zero-based grid position plus one, preserved across pages.
  Main-grid sponsored placements are included. Banner ads and cross-sell carousels
  have separate placements and are excluded from grid ranking. Actual repeated
  products at distinct grid positions are retained.
- `sponsored` is `yes` when the observed `meta.tags` includes `SPONSORED`.
- **Price defaults to raw `sellingPrice` units. Currency scaling has not been
  independently verified against the website.** If that comparison confirms
  paise, rerun with `--price-divisor 100` to produce rupees. No silent conversion
  is applied. Original values remain in raw responses.
- Stock is derived from `outOfStock`, independently of delivery availability.
  Quantity is the API's `availableQuantity`, not a guarantee of physical inventory.
  Missing price, brand, quantity, or stock values are left blank.
- `store_id` comes from each product, which may belong to the secondary store.
  The product stores are checked against stores resolved for the selected address.
- `crawled_at` is an ISO 8601 UTC timestamp captured after each live search response.
- All brands returned in the search grid are retained to preserve search rank.
  The assignment's final choice of a focus brand has not yet been made.

## Collection and validation

The collector directly calls the platform endpoints observed in the HAR. It uses
address autocomplete, selects suggestion 1, fetches its coordinates, resolves
store serviceability through `get_page`, then sends those live store IDs with each
search. Pagination follows returned `nextPageParams` until `hasReachedEnd` is true.
It checks page numbers, product counts, advancing positions, repeated page content,
and returned store IDs. Raw responses support later audit and browser comparison.
The changing reported total count is recorded, but isn't treated as a stable
snapshot: inventory and ranking can change while a crawl is running.

Requests are sequential, spaced by at least 3 seconds, with up to three attempts
for network timeouts/connections and HTTP 429/502/503/504. Short numeric Retry-After
values are respected; long or date-form values are recorded as failures for later
review. HTTP 429 without Retry-After uses 15/30-second waits. Persistent rate
limits, authentication failures, and security challenges stop the whole run;
they are not bypassed.
The HAR supplies session credentials and request templates, not product data.
Those captured credentials/signatures may expire; session renewal is not automated.
No browser is driven by the collector.

CSV rows are flushed after each page. A summary records partial or failed searches;
an incomplete run exits with a nonzero status. To continue after a cooldown or
session refresh, supply the same output folder with `--resume`:

```powershell
.\.venv\Scripts\python.exe part1\crawl_searches.py --har "C:\Users\jeeva\Downloads\www.zepto.com3.har" --output-dir "part1/private/assignment_crawl_01" --resume --delay 10
```

Resume backs up the prior CSV, rebuilds it from saved raw pages without duplicated
rows, and requests missing pages. Original CSV timestamps are retained. Saved
address selections and their API store mappings are reused to preserve the run's
delivery point. A long interrupted crawl mixes collection times; it is not a
single-time inventory snapshot. Without `--resume`, a new invocation starts a new
run. `--max-pages` defaults to 100 per keyword as a safety bound; reaching that
bound marks the search incomplete. Browser checks of ordering, price scale, and
sponsored markers across the assignment locations remain necessary before submission.

HAR files and outputs are ignored by Git because they may contain session or
account-related fields. Review and redact raw responses before sharing examples.

## Offline checks

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s part1 -p "test_*.py" -v
```
