"""Initialize SQLite or collect/resume QuickShelf searches."""

import argparse
import json
import logging

from part2.config import API_BASE_URL, DATABASE_PATH, END_DATE, START_DATE
from part2.crawler.api_client import APIClient, RequestFailed
from part2.crawler.crawler import Crawler
from part2.database import initialize_database


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=("init", "crawl"), default="init")
    parser.add_argument("--database", default=str(DATABASE_PATH))
    parser.add_argument("--base-url", default=API_BASE_URL)
    parser.add_argument("--start-date", default=START_DATE)
    parser.add_argument("--end-date", default=END_DATE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--resume", type=int, metavar="RUN_ID")
    mode.add_argument("--fresh", action="store_true", help="Create a new run instead of auto-resuming")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    engine = initialize_database(args.database)
    try:
        if args.command == "init":
            print(f"Database initialized: {engine.url.database}")
            return 0
        result = Crawler(engine, APIClient(base_url=args.base_url)).run(
            args.start_date, args.end_date, resume_id=args.resume, fresh=args.fresh,
        )
        print(json.dumps(result))
        return 0 if result["status"] == "completed" else 1
    except KeyboardInterrupt:
        logging.warning("Interrupted. Run the same crawl command again to resume saved progress.")
        return 130
    except (RequestFailed, ValueError) as exc:
        logging.error("%s", exc)
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
