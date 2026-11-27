"""Initialize SQLite, crawl QuickShelf, or calculate coverage and performance."""

import argparse
import json
import logging
from pathlib import Path
import sqlite3

from part2.checks import build_coverage_report, format_coverage_report
from part2.analytics import build_analytics_report, format_analytics_report
from part2.config import API_BASE_URL, DATABASE_PATH, END_DATE, START_DATE
from part2.crawler.api_client import APIClient, RequestFailed
from part2.crawler.crawler import Crawler
from part2.database import initialize_database


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=("init", "crawl", "report", "analytics"), default="init")
    parser.add_argument("--database", default=str(DATABASE_PATH))
    parser.add_argument("--base-url", default=API_BASE_URL)
    parser.add_argument("--start-date")
    parser.add_argument("--end-date")
    parser.add_argument("--run-id", type=int, help="Collection to report; defaults to latest")
    parser.add_argument("--city", help="Report filter")
    parser.add_argument("--store-id", help="Report filter")
    parser.add_argument("--keyword", help="Report filter")
    parser.add_argument("--brand", default="Peakfuel", help="Analytics focus brand")
    parser.add_argument("--format", choices=("text", "json"), default="text", help="Report stdout format")
    parser.add_argument("--output", help="Save the complete report as JSON")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--resume", type=int, metavar="RUN_ID")
    mode.add_argument("--fresh", action="store_true", help="Create a new run instead of auto-resuming")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    engine = None
    try:
        if args.command in ("report", "analytics"):
            if args.resume is not None or args.fresh:
                raise ValueError("Use --run-id to select a report collection")
            if args.output and Path(args.output).resolve() == Path(args.database).resolve():
                raise ValueError("Report output cannot overwrite the database")
            builder = build_coverage_report if args.command == "report" else build_analytics_report
            extra = {} if args.command == "report" else {"brand": args.brand}
            report = builder(
                args.database, run_id=args.run_id, start_date=args.start_date,
                end_date=args.end_date, city=args.city, store_id=args.store_id,
                keyword=args.keyword, **extra,
            )
            serialized = json.dumps(report, indent=2)
            if args.output:
                output = Path(args.output)
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(serialized + "\n", encoding="utf-8")
                logging.info("Saved %s report: %s", args.command, output.resolve())
            formatter = format_coverage_report if args.command == "report" else format_analytics_report
            print(serialized if args.format == "json" else formatter(report))
            checks = report["checks"] if args.command == "report" else report["quality"]["checks"]
            return 0 if checks["passed"] else 2
        engine = initialize_database(args.database)
        if args.command == "init":
            print(f"Database initialized: {engine.url.database}")
            return 0
        result = Crawler(engine, APIClient(base_url=args.base_url)).run(
            args.start_date or START_DATE, args.end_date or END_DATE,
            resume_id=args.resume, fresh=args.fresh,
        )
        print(json.dumps(result))
        return 0 if result["status"] == "completed" else 1
    except KeyboardInterrupt:
        logging.warning("Interrupted. Run the same crawl command again to resume saved progress.")
        return 130
    except (RequestFailed, ValueError, OSError, sqlite3.DatabaseError) as exc:
        logging.error("%s", exc)
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
