"""Collect all assignment searches using the functions in first_search.py.

Each CSV row is one main-grid product occurrence, not one search keyword.
Raw responses and a run summary are stored alongside results.csv.
"""

import argparse
import csv
import hashlib
import json
import shutil
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import requests

from first_search import (
    ADDRESSES, load_templates, resolve_address, resolve_stores,
    save_json, search_products, top_products, store_headers_from_response,
)


KEYWORDS = [
    "protein bar", "peanut butter", "greek yogurt", "cold coffee",
    "energy drink", "dark chocolate", "muesli", "ice cream", "chips", "paneer",
]
CSV_COLUMNS = [
    "locality", "keyword", "position", "product", "brand", "sponsored",
    "price", "in stock", "units available", "store_id", "crawled_at",
]


class CrawlStopped(Exception):
    """A persistent limit or auth/challenge stops the entire run."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class CrawlSession(requests.Session):
    """Pace requests; retry only transient failures, never auth/challenges."""

    def __init__(self, delay: float):
        super().__init__()
        self.delay = delay
        self.last_request = 0.0

    def request(self, method, url, **kwargs):
        for attempt in range(3):
            time.sleep(max(0, self.delay - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            try:
                response = super().request(method, url, **kwargs)
            except (requests.Timeout, requests.ConnectionError):
                if attempt == 2:
                    raise
                print("Transient network failure; retrying.")
                time.sleep(2 ** attempt)
                continue
            if response.status_code in {401, 403} or response.headers.get("x-amzn-waf-action"):
                status = response.status_code
                response.close()
                raise CrawlStopped(f"HTTP {status}: authentication or browser challenge; refresh session before another run.")
            if response.status_code == 429 and attempt == 2:
                response.close()
                raise CrawlStopped("HTTP 429 persisted after retries; crawl stopped to respect the rate limit.")
            if response.status_code not in {429, 502, 503, 504} or attempt == 2:
                return response
            wait = response.headers.get("Retry-After")
            if wait is not None:
                # Do not retry early when a long/date-form wait is requested.
                try:
                    seconds = float(wait)
                except ValueError:
                    if response.status_code == 429:
                        response.close()
                        raise CrawlStopped("HTTP 429 requires a date-form cooldown; retry later.")
                    return response
                if not 0 <= seconds <= 30:
                    if response.status_code == 429:
                        response.close()
                        raise CrawlStopped("HTTP 429 requires a longer cooldown; retry later.")
                    return response
            else:
                seconds = (15 * (attempt + 1)) if response.status_code == 429 else 2 ** attempt
            print(f"HTTP {response.status_code}; retrying after {seconds:g}s.")
            response.close()
            time.sleep(seconds)
        raise RuntimeError("Request retry loop ended unexpectedly.")


def csv_row(product: dict, address: str, keyword: str, crawled_at: str, divisor: Decimal) -> dict:
    price = product["selling_price_raw"]
    stock = product["out_of_stock"]
    return {
        "locality": address,
        "keyword": keyword,
        "position": product["position"],
        "product": product["product"],
        "brand": product["brand"] or "",
        "sponsored": "yes" if product["sponsored"] else "no",
        "price": "" if price is None else format(Decimal(str(price)) / divisor, "f"),
        "in stock": "" if stock is None else ("no" if stock else "yes"),
        "units available": product["available_quantity"],
        "store_id": product["store_id"],
        "crawled_at": crawled_at,
    }


def collect_keyword(session, template, stores, address, keyword, raw_dir, writer, csv_file, divisor, record, max_pages,
                    resume=False, timestamps=None, on_page=None):
    page = 0
    page_params = None
    seen_content = set()
    previous_position = 0
    for _ in range(max_pages):
        raw_path = raw_dir / f"page_{page:03d}.json"
        metadata_path = raw_dir / f"page_{page:03d}_meta.json"
        if resume and raw_path.exists():
            data = json.loads(raw_path.read_text(encoding="utf-8"))
            if metadata_path.exists():
                crawled_at = json.loads(metadata_path.read_text(encoding="utf-8"))["crawled_at"]
            else:
                # Earlier versions didn't save page metadata; keep original CSV
                # timestamps when available, else use the raw-file save time.
                crawled_at = datetime.fromtimestamp(raw_path.stat().st_mtime, timezone.utc).isoformat()
            print(f"Reusing saved page {page}: {keyword}")
        else:
            data = search_products(session, template, stores, keyword, page_params)
            crawled_at = utc_now()
            save_json(raw_path, data)
            save_json(metadata_path, {"crawled_at": crawled_at})
        record["pages"] += 1
        if data.get("currentPage") != page:
            raise ValueError("Returned page number differs from requested page.")
        products = top_products(data, limit=None)
        expected_stores = set(stores.get("store_ids", "").split(","))
        if stores and any(p["store_id"] not in expected_stores for p in products):
            raise ValueError("Saved page products disagree with the selected address stores.")
        if len(products) != data.get("pageProductCount"):
            raise ValueError("Parsed grid count differs from reported page product count.")
        if products:
            if products[0]["position"] <= previous_position:
                raise ValueError("Search ranks overlap earlier pages; inspect pagination.")
            content = [(p["product_variant_id"], p["store_id"]) for p in products]
            fingerprint = hashlib.sha256(json.dumps(content).encode()).hexdigest()
            if fingerprint in seen_content:
                raise ValueError("API repeated a page of products; crawl stopped for this keyword.")
            seen_content.add(fingerprint)
            for product in products:
                timestamp = (timestamps or {}).get((address, keyword, str(product["position"])), crawled_at)
                writer.writerow(csv_row(product, address, keyword, timestamp, divisor))
            csv_file.flush()
            record["rows"] += len(products)
            previous_position = products[-1]["position"]
        record["last_reported_total"] = data.get("totalProductCount")
        if on_page:
            on_page()
        if data.get("hasReachedEnd") is True:
            record["status"] = "complete"
            return
        next_params = data.get("nextPageParams")
        if not isinstance(next_params, dict):
            raise ValueError("API has more results but supplies no next-page parameters.")
        next_page = next_params.get("pageNumber")
        if not isinstance(next_page, int) or next_page <= page:
            raise ValueError("API supplied a non-advancing next page.")
        # Only pagination parameters observed in this API response are reused.
        if set(next_params) - {"pageNumber", "filterMode"}:
            raise ValueError("Unrecognized pagination parameters; inspect raw response.")
        page_params = next_params
        page = next_page
    raise ValueError("Page safety limit reached before the API reported the end.")


def safe_error(error: Exception) -> str:
    if isinstance(error, requests.RequestException):
        return f"Network failure ({type(error).__name__})"
    if isinstance(error, json.JSONDecodeError):
        return "Invalid JSON in input or response"
    if isinstance(error, ValueError):
        return str(error)
    return f"Unexpected file/schema error ({type(error).__name__})"


def run_crawl(har: Path, output_dir: Path, delay: float, divisor: Decimal, max_pages: int, resume: bool = False) -> int:
    templates = load_templates(har)
    timestamps = {}
    previous_summary = {}
    if resume:
        previous_summary = json.loads((output_dir / "summary.json").read_text(encoding="utf-8"))
        if Decimal(previous_summary["price_divisor"]) != divisor:
            raise ValueError("Resume must use the original price divisor.")
        csv_path = output_dir / "results.csv"
        if csv_path.exists():
            with csv_path.open(encoding="utf-8-sig", newline="") as source:
                for row in csv.DictReader(source):
                    timestamps[(row["locality"], row["keyword"], row["position"])] = row["crawled_at"]
            backup = output_dir / ("results_before_resume_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".csv")
            shutil.copy2(csv_path, backup)
    else:
        output_dir.mkdir(parents=True, exist_ok=False)
    summary = {
        "started_at": previous_summary.get("started_at", utc_now()), "status": "running",
        "resumed_at": utc_now() if resume else None,
        "expected_searches": len(ADDRESSES) * len(KEYWORDS),
        "price_divisor": str(divisor),
        "price_units": "raw API units, currency scale unverified" if divisor == 1 else "raw API price / configured divisor",
        "rank_scope": "main product grid, includes grid ads; excludes banners and cross-sell carousels",
        "locations": [], "searches": [],
    }

    def checkpoint():
        temporary = output_dir / "summary.tmp"
        temporary.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        temporary.replace(output_dir / "summary.json")

    checkpoint()
    try:
        with CrawlSession(delay) as session, (output_dir / "results.csv").open("w" if resume else "x", newline="", encoding="utf-8-sig") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            csv_file.flush()
            for number, address in ADDRESSES.items():
                print(f"\nAddress {number}: {address}")
                location_dir = output_dir / "raw" / f"address_{number}"
                location_record = {"input_address": address, "status": "resolving"}
                summary["locations"].append(location_record)
                try:
                    if resume and (location_dir / "selection.json").exists() and (location_dir / "location.json").exists():
                        selected = json.loads((location_dir / "selection.json").read_text(encoding="utf-8"))
                        if selected["input_address"] != address:
                            raise ValueError("Saved location selection does not match this assignment address.")
                        location = json.loads((location_dir / "location.json").read_text(encoding="utf-8"))
                        stores = store_headers_from_response(location)
                        print("Reusing this run's saved address selection and API store mapping.")
                    else:
                        suggestions, details, selected = resolve_address(session, templates, address)
                        location_record.update(selected)
                        location, stores = resolve_stores(session, templates["location"], selected["latitude"], selected["longitude"])
                        for filename, data in [("autocomplete", suggestions), ("details", details), ("location", location), ("selection", selected)]:
                            # An interrupted location lookup may have left files.
                            # Use an atomic write when replacing that incomplete lookup.
                            path = location_dir / f"{filename}.json"
                            if path.exists():
                                temp = path.with_suffix(".tmp")
                                temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                                temp.replace(path)
                            else:
                                save_json(path, data)
                    location_record.update(selected)
                    location_record.update(status="resolved", primary_store_id=stores["store_id"])
                except (ValueError, requests.RequestException, KeyError, TypeError, AttributeError) as error:
                    location_record.update(status="failed", error=safe_error(error))
                    for keyword in KEYWORDS:
                        summary["searches"].append({"locality": address, "keyword": keyword, "status": "not_run", "rows": 0, "pages": 0, "error": "Location resolution failed"})
                    checkpoint()
                    continue
                for keyword in KEYWORDS:
                    print(f"Search: {keyword}")
                    record = {"locality": address, "keyword": keyword, "status": "running", "rows": 0, "pages": 0}
                    summary["searches"].append(record)
                    checkpoint()
                    try:
                        collect_keyword(
                            session, templates["search"], stores, address, keyword,
                            location_dir / keyword.replace(" ", "_"), writer, csv_file,
                            divisor, record, max_pages, resume, timestamps, checkpoint,
                        )
                    except (ValueError, requests.RequestException, KeyError, TypeError, AttributeError) as error:
                        record.update(status="partial" if record["rows"] else "failed", error=safe_error(error))
                        print(f"Search incomplete: {record['error']}")
                    checkpoint()
    except KeyboardInterrupt:
        summary["interrupted"] = True
        print("Stopped; collected rows and raw responses are retained.")
    except CrawlStopped as error:
        summary["stopped_reason"] = str(error)
        print(str(error))
    finally:
        for record in summary["searches"]:
            if record["status"] == "running":
                record["status"] = "partial" if record["rows"] else "failed"
        attempted = {(r["locality"], r["keyword"]) for r in summary["searches"]}
        for address in ADDRESSES.values():
            for keyword in KEYWORDS:
                if (address, keyword) not in attempted:
                    summary["searches"].append({"locality": address, "keyword": keyword,
                                               "status": "not_run", "rows": 0, "pages": 0})
        completed = sum(r["status"] == "complete" for r in summary["searches"])
        summary.update(
            finished_at=utc_now(), completed_searches=completed,
            total_rows=sum(r["rows"] for r in summary["searches"]),
            status="complete" if completed == summary["expected_searches"] else "incomplete",
        )
        checkpoint()
    print(f"\nCompleted searches: {completed}/{summary['expected_searches']}")
    print(f"CSV rows: {summary['total_rows']}")
    print(f"Output: {output_dir.resolve()}")
    return 0 if summary["status"] == "complete" else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--har", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--resume", action="store_true", help="Reuse saved raw pages in --output-dir; rebuild CSV without duplicated rows.")
    parser.add_argument("--delay", type=float, default=3.0, help="Minimum seconds between requests.")
    parser.add_argument("--max-pages", type=int, default=100, help="Safety limit per search; reaching it marks a search incomplete.")
    parser.add_argument("--price-divisor", type=Decimal, default=Decimal(1), help="Default keeps raw units. Use 100 only after verifying API prices are paise.")
    args = parser.parse_args()
    if args.resume and args.output_dir is None:
        parser.error("--resume requires --output-dir for an existing run.")
    if args.delay < 0 or args.max_pages < 1 or not args.price_divisor.is_finite() or args.price_divisor <= 0:
        parser.error("Delay must be nonnegative; max pages and price divisor must be positive.")
    if args.output_dir is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        args.output_dir = Path(f"part1/private/crawl_{stamp}")
    try:
        return run_crawl(args.har, args.output_dir, args.delay, args.price_divisor, args.max_pages, args.resume)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(safe_error(error))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
