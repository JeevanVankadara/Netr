"""Run all assignment searches and write one fresh CSV across every page."""

import argparse
import csv
import json
import math
import shutil
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import requests

from api_client import CrawlSession, CrawlStopped, safe_error
from config import ADDRESSES, CSV_COLUMNS, KEYWORDS, LOCAL, ROOT
from locations import resolve_address, resolve_stores
from search import extract_products, iter_search_pages
from session_config import configure
from storage import csv_row, save_json, utc_now


def collect_keyword(session, template, stores, address, keyword, raw_dir,
                    writer, output, divisor, record, checkpoint,
                    resume_state=None):
    """Write each validated search page to the shared CSV and update coverage."""
    for page, timestamp, products, data, warnings in iter_search_pages(
        session, template, stores, keyword, raw_dir, **(resume_state or {}),
    ):
        for product in products:
            writer.writerow(csv_row(product, address, keyword, timestamp, divisor))
        output.flush()
        record["pages"] += 1
        record["rows"] += len(products)
        if warnings:
            record.setdefault("warnings", []).append({"page": page, "messages": warnings})
        record.update(last_page=page, last_reported_total=data.get("totalProductCount"),
                      last_has_reached_end=data.get("hasReachedEnd"),
                      next_page_params=data.get("nextPageParams"))
        if data.get("hasReachedEnd") is True:
            record.update(status="complete", end_evidence="API hasReachedEnd=true", finished_at=timestamp)
        checkpoint()


def run_crawl(templates: dict, args) -> int:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    resume = getattr(args, "resume", None)
    csv_path = resume or args.output or ROOT / "public" / "zepto" / stamp / "results.csv"
    summary_path = csv_path.with_name(csv_path.stem + "_summary.json")
    if not resume and (csv_path.exists() or summary_path.exists()):
        raise ValueError("Output already exists; choose a new --output filename. Existing CSVs are never overwritten.")
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if resume else {
        "started_at": utc_now(), "status": "running", "expected_searches": 30,
        "scope": "all pages of main search grid, including sponsored grid cards; excludes separate banners and cross-sell",
        "price_divisor": str(args.price_divisor),
        "price_units": "raw API units; currency scale unverified" if args.price_divisor == 1 else "raw price / configured divisor",
        "searches": [],
    }
    raw_run_id = summary.get("raw_run_id", csv_path.parent.name) if resume else stamp
    # A legacy run's directory name is its timestamp. Never resolve arbitrary
    # paths from a summary outside the local run directory.
    if Path(raw_run_id).name != raw_run_id or raw_run_id in {".", ".."}:
        raise ValueError("Invalid raw run ID in summary.")
    raw_root = LOCAL / "runs" / raw_run_id
    existing_rows = {}
    if resume:
        if not raw_root.is_dir():
            raise ValueError("Saved raw responses are required to resume this run.")
        if Decimal(summary["price_divisor"]) != args.price_divisor:
            raise ValueError("Resume must use the original price divisor.")
        with csv_path.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            if reader.fieldnames != CSV_COLUMNS:
                raise ValueError("Existing CSV columns do not match the assignment.")
            seen = set()
            for row in reader:
                key = (row["locality"], row["keyword"], row["position"])
                if key in seen:
                    raise ValueError("Existing CSV has duplicate search ranks; resolve before resuming.")
                seen.add(key)
                existing_rows.setdefault(key[:2], []).append(row)
        for record in summary["searches"]:
            count = len(existing_rows.get((record["locality"], record["keyword"]), []))
            if count != record["rows"]:
                raise ValueError("CSV and checkpoint row counts disagree; no rows were changed.")
        backups = raw_root / "backups"
        backups.mkdir(parents=True, exist_ok=True)
        shutil.copy2(csv_path, backups / f"results_before_resume_{stamp}.csv")
        shutil.copy2(summary_path, backups / f"summary_before_resume_{stamp}.json")
        summary.update(status="running", resumed_at=utc_now())
        summary.pop("stopped_reason", None)
    summary["raw_run_id"] = raw_run_id
    records = {(r["locality"], r["keyword"]): r for r in summary["searches"]}

    def checkpoint():
        temporary = summary_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        temporary.replace(summary_path)

    checkpoint()
    try:
        with CrawlSession(args.delay) as session, csv_path.open("a" if resume else "x", newline="", encoding="utf-8-sig") as output:
            writer = csv.DictWriter(output, fieldnames=CSV_COLUMNS)
            if not resume:
                writer.writeheader()
            output.flush()
            for number, address in ADDRESSES.items():
                if resume and all(records.get((address, k), {}).get("status") == "complete" for k in KEYWORDS):
                    print(f"Skipping complete address: {address}")
                    continue
                print(f"Address {number}: {address}")
                original_location_dir = raw_root / f"address_{number}"
                location_dir = (raw_root / "resumes" / stamp / f"address_{number}") if resume else original_location_dir
                try:
                    selection_path = original_location_dir / "selection.json"
                    if resume and selection_path.exists():
                        selected = json.loads(selection_path.read_text(encoding="utf-8"))
                        if selected["input_address"] != address:
                            raise ValueError("Saved delivery point does not match the requested address.")
                        print("Using the original run's selected delivery point.")
                    else:
                        suggestions, details, selected = resolve_address(session, templates, address)
                        save_json(location_dir / "autocomplete.json", suggestions)
                        save_json(location_dir / "details.json", details)
                    location, stores = resolve_stores(session, templates["location"], selected["latitude"], selected["longitude"])
                    save_json(location_dir / "location.json", location)
                    save_json(location_dir / "selection.json", selected)
                except (ValueError, requests.RequestException, KeyError, TypeError, AttributeError) as error:
                    print(safe_error(error))
                    for keyword in KEYWORDS:
                        if (address, keyword) not in records:
                            record = {"locality": address, "keyword": keyword,
                                      "status": "not_run", "rows": 0, "pages": 0, "error": "Location resolution failed"}
                            summary["searches"].append(record)
                            records[(address, keyword)] = record
                    checkpoint()
                    continue
                for keyword in KEYWORDS:
                    record = records.get((address, keyword))
                    if record and record["status"] == "complete":
                        print(f"Skipping complete search: {keyword}")
                        continue
                    if record is None:
                        record = {"locality": address, "keyword": keyword, "status": "running", "rows": 0, "pages": 0}
                        summary["searches"].append(record)
                        records[(address, keyword)] = record
                    record["status"] = "running"
                    record.pop("error", None)
                    print(f"Search: {keyword} (all pages)")
                    checkpoint()
                    try:
                        state = None
                        if resume and record["rows"]:
                            rows = existing_rows[(address, keyword)]
                            if not {r["store_id"] for r in rows}.issubset(set(stores["store_ids"].split(","))):
                                raise ValueError("Serving stores changed since the saved pages; cannot mix their results.")
                            params = record.get("next_page_params")
                            if params is None:
                                # Read the last valid legacy page, never the failed/repeated page.
                                last = original_location_dir / keyword.replace(" ", "_") / f"page_{record['last_page']:04d}.json"
                                params = json.loads(last.read_text(encoding="utf-8")).get("nextPageParams")
                            if not isinstance(params, dict) or set(params) - {"pageNumber", "filterMode"} or not isinstance(params.get("pageNumber"), int) or params["pageNumber"] <= record["last_page"]:
                                raise ValueError("Saved search has no valid next-page checkpoint.")
                            state = {"start_page": params["pageNumber"], "page_params": params,
                                     "last_position": max(int(r["position"]) for r in rows)}
                            print(f"Resuming {keyword} at page {params['pageNumber']}; retaining {len(rows)} rows.")
                        collect_keyword(session, templates["search"], stores, address, keyword,
                            location_dir / keyword.replace(" ", "_"), writer, output,
                            args.price_divisor, record, checkpoint, state)
                    except (ValueError, requests.RequestException, KeyError, TypeError, AttributeError) as error:
                        record.update(status="partial" if record["rows"] else "failed",
                                      error="Collection or validation failed; see terminal and local raw data")
                        print(safe_error(error))
                    checkpoint()
    except CrawlStopped as error:
        summary["stopped_reason"] = str(error)
        print(str(error))
    except KeyboardInterrupt:
        summary["stopped_reason"] = "Interrupted by user"
    finally:
        for record in summary["searches"]:
            if record["status"] == "running":
                record["status"] = "partial" if record["rows"] else "failed"
        seen = {(r["locality"], r["keyword"]) for r in summary["searches"]}
        for address in ADDRESSES.values():
            for keyword in KEYWORDS:
                if (address, keyword) not in seen:
                    summary["searches"].append({"locality": address, "keyword": keyword, "status": "not_run", "rows": 0, "pages": 0})
        complete = sum(r["status"] == "complete" for r in summary["searches"])
        summary.update(status="complete" if complete == 30 else "incomplete", completed_searches=complete,
                       total_rows=sum(r["rows"] for r in summary["searches"]), finished_at=utc_now())
        checkpoint()
    print(f"Completed searches: {complete}/30 | CSV rows: {summary['total_rows']}")
    print(f"CSV: {csv_path.resolve()}")
    return 0 if complete == 30 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--har", type=Path, help="Optional import of fresh request templates from a HAR.")
    parser.add_argument("--import-stdin", action="store_true", help="Import one cURL (bash) request piped from Get-Clipboard -Raw.")
    parser.add_argument("--configure-only", action="store_true", help="Save templates without making API calls.")
    parser.add_argument("--output", type=Path, help="New CSV filename; defaults to public/zepto/<timestamp>/results.csv.")
    parser.add_argument("--resume", type=Path, help="Continue an existing CSV and its summary, skipping complete searches.")
    parser.add_argument("--delay", type=float, default=10.0, help="Minimum seconds between requests.")
    parser.add_argument("--price-divisor", type=Decimal, default=Decimal(1), help="Keep raw units by default; use 100 only after confirming paise.")
    args = parser.parse_args()
    if args.resume and args.output:
        parser.error("Choose --resume or --output, not both.")
    if not math.isfinite(args.delay) or args.delay < 0 or not args.price_divisor.is_finite() or args.price_divisor <= 0:
        parser.error("Delay must be finite/nonnegative; price divisor must be finite/positive.")
    try:
        templates = configure(args)
        return 0 if args.configure_only else run_crawl(templates, args)
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as error:
        print(f"Could not process file or configuration ({type(error).__name__}).")
        return 1
    except ValueError as error:
        print(str(error))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
