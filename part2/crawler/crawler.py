"""Coordinate discovery, tasks, page validation and SQLite checkpoints."""

from datetime import date
import logging

from part2.config import END_DATE, START_DATE
from .api_client import RequestFailed, ResponseError
from .checkpoint import Checkpoint


logger = logging.getLogger(__name__)


def validate_page(data, job, page_number, expected_total):
    """Reject silent failures and inconsistent pages before saving observations."""
    def require(condition, code, message):
        if not condition:
            raise ResponseError(code, message)

    require(data.get("store_id") == job["store_id"], "STORE_MISMATCH", "Returned store differs from requested store")
    require(data.get("keyword") == job["keyword"] and data.get("day") == job["search_date"],
            "IDENTITY_MISMATCH", "Returned keyword or date differs from request")
    require(type(data.get("page")) is int and data["page"] == page_number,
            "PAGE_MISMATCH", "Returned page differs from request")
    require("total" in data, "MISSING_TOTAL", "Missing total; empty results cannot be trusted")
    total = data["total"]
    require(type(total) is int and 0 <= total <= 24, "INVALID_TOTAL", "Total must be an integer from 0 to 24")
    require(expected_total is None or total == expected_total,
            "TOTAL_MISMATCH", "Total changed between pages")
    require(type(data.get("has_next")) is bool, "INVALID_PAGINATION", "has_next must be boolean")
    require(isinstance(data.get("results"), list), "INVALID_RESULTS", "results must be a list")
    first = (page_number - 1) * 8
    require(page_number == 1 or first < total, "INVALID_PAGINATION", "Page is beyond the result set")
    require(data["has_next"] == (page_number * 8 < total),
            "INVALID_PAGINATION", "has_next disagrees with total")
    rows = data["results"]
    require(len(rows) == min(8, max(0, total - first)), "COUNT_MISMATCH", "Page length disagrees with total")
    for position, row in enumerate(rows, first + 1):
        require(isinstance(row, dict), "INVALID_PRODUCT", "Product must be an object")
        require(type(row.get("position")) is int and row["position"] == position,
                "INVALID_POSITION", "Positions must be consecutive and match the requested page")
        for key in ("product_id", "title", "brand"):
            require(isinstance(row.get(key), str) and bool(row[key].strip()),
                    "INVALID_PRODUCT", f"Missing product {key}")
        for key in ("price", "mrp"):
            require(type(row.get(key)) is int and row[key] >= 0,
                    "INVALID_PRODUCT", f"Invalid product {key}")
        for key in ("in_stock", "sponsored"):
            require(type(row.get(key)) is bool, "INVALID_PRODUCT", f"{key} must be boolean")


class Crawler:
    def __init__(self, engine, client):
        self.checkpoint = Checkpoint(engine)
        self.client = client

    def run(self, start_date=START_DATE, end_date=END_DATE, resume_id=None, fresh=False):
        if resume_id is None:
            start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
            if not date.fromisoformat(START_DATE) <= start <= end <= date.fromisoformat(END_DATE):
                raise ValueError(f"Dates must be within {START_DATE} to {END_DATE}")
            if not fresh:
                resume_id = self.checkpoint.latest_unfinished(self.client.base_url, start_date, end_date)
        if resume_id is not None:
            run = self.checkpoint.get_run(resume_id)
            if run["base_url"] != self.client.base_url:
                raise ValueError("Resume API URL must match the original run")
            self.checkpoint.resume(resume_id)
            run_id = resume_id
        else:
            stores = self.client.get_stores()
            keywords = self.client.get_keywords()
            run_id = self.checkpoint.create_run(
                self.client.base_url, start_date, end_date, stores, keywords,
                {"timeout": self.client.timeout, "interval": self.client.interval,
                 "max_attempts": self.client.max_attempts},
            )
        logger.info("Run %s: collecting unfinished searches", run_id)
        for job in self.checkpoint.pending_jobs(run_id):
            self.checkpoint.start_job(job["job_id"])
            page = self.checkpoint.next_page(job["job_id"])
            try:
                while page is not None:
                    expected_total = job["expected_total"]
                    data = self.client.get_search_page(
                        job["store_id"], job["keyword"], job["search_date"], page,
                        validator=lambda data: validate_page(data, job, page, expected_total),
                        on_attempt=lambda attempt: self.checkpoint.record_attempt(job["job_id"], page, attempt),
                    )
                    job["expected_total"] = data["total"]
                    if not data["has_next"]:
                        break
                    page += 1
            except RequestFailed as exc:
                self.checkpoint.mark_incomplete(job["job_id"], str(exc))
                logger.warning("Job %s incomplete: %s", job["job_id"], exc)
            logger.info("Job %s processed (%s, %s, %s)", job["job_id"],
                        job["store_id"], job["keyword"], job["search_date"])
        return self.checkpoint.finish_run(run_id)
