"""Exercise SQLite constraints with foreign-key enforcement enabled."""

import unittest

from sqlalchemy import create_engine, event, insert, inspect, select
from sqlalchemy.exc import IntegrityError

from part2.models import (
    Base, CrawlRun, Keyword, QualityIssue, SearchJob, SearchPage, SearchResult, Store,
)
from part2.models.base import utc_now


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(self.engine)
        with self.engine.begin() as conn:
            conn.execute(insert(Store), dict(
                store_id="S01", name="Koramangala", city="Bengaluru",
                latitude=12.9352, longitude=77.6245,
            ))
            conn.execute(insert(Keyword), dict(keyword="protein bar", monthly_searches=92000))
            conn.execute(insert(CrawlRun), dict(
                run_id=1, base_url="http://127.0.0.1:8765",
                start_date="2026-11-01", end_date="2026-11-14",
            ))
            conn.execute(insert(SearchJob), self.job(1))

    def tearDown(self):
        self.engine.dispose()

    @staticmethod
    def job(job_id, **changes):
        values = dict(
            job_id=job_id, run_id=1, store_id="S01", keyword="protein bar",
            search_date="2026-11-05", monthly_searches=92000,
        )
        return values | changes

    @staticmethod
    def page(attempt_id, **changes):
        values = dict(
            page_attempt_id=attempt_id, job_id=1, page_number=1,
            attempt_number=1, http_status=200, returned_store_id="S01",
            reported_total=1, has_next=0, result_count=1,
            validation_status="accepted", response_body='{"total": 1}',
            received_at=utc_now(), duration_ms=10,
        )
        return values | changes

    @staticmethod
    def result(**changes):
        return dict(
            job_id=1, page_attempt_id=1, position=1, product_id="P001",
            title="Peakfuel Protein Bar", brand="Peakfuel", price=80, mrp=100,
            in_stock=1, sponsored=0,
        ) | changes

    def add(self, model, values):
        with self.engine.begin() as conn:
            conn.execute(insert(model), values)

    def test_all_seven_tables_created(self):
        self.assertEqual(set(inspect(self.engine).get_table_names()), {
            "stores", "keywords", "crawl_runs", "search_jobs", "search_pages",
            "search_results", "quality_issues",
        })

    def test_defaults_and_unknown_total(self):
        with self.engine.connect() as conn:
            job = conn.execute(select(SearchJob.__table__)).mappings().one()
        self.assertEqual(job["status"], "pending")
        self.assertEqual(job["attempt_count"], 0)
        self.assertIsNone(job["expected_total"])
        self.assertTrue(job["created_at"].endswith("+00:00"))

    def test_duplicate_job_rejected(self):
        with self.assertRaises(IntegrityError):
            self.add(SearchJob, self.job(2))

    def test_invalid_status_and_unknown_store_rejected(self):
        for changes in ({"status": "done"}, {"store_id": "UNKNOWN"}):
            with self.subTest(changes=changes), self.assertRaises(IntegrityError):
                self.add(SearchJob, self.job(2, search_date="2026-11-06", **changes))

    def test_retry_history_and_single_accepted_page(self):
        self.add(SearchPage, self.page(
            1, validation_status="rejected", http_status=502,
            reported_total=None, error_code="HTTP_ERROR",
        ))
        self.add(SearchPage, self.page(2, attempt_number=2))
        with self.assertRaises(IntegrityError):
            self.add(SearchPage, self.page(3, attempt_number=3))
        with self.engine.connect() as conn:
            self.assertEqual(len(conn.execute(select(SearchPage.__table__)).all()), 2)

    def test_valid_empty_page_and_missing_total(self):
        with self.assertRaises(IntegrityError):
            self.add(SearchPage, self.page(1, reported_total=None, result_count=0))
        self.add(SearchPage, self.page(1, reported_total=0, result_count=0))

    def test_duplicate_position_and_invalid_boolean_rejected(self):
        self.add(SearchPage, self.page(1))
        self.add(SearchResult, self.result())
        for changes in ({"product_id": "P002"}, {"position": 2, "in_stock": 2}):
            with self.subTest(changes=changes), self.assertRaises(IntegrityError):
                self.add(SearchResult, self.result(**changes))

    def test_page_and_job_must_agree(self):
        self.add(SearchPage, self.page(1))
        self.add(SearchJob, self.job(2, search_date="2026-11-06"))
        with self.assertRaises(IntegrityError):
            self.add(SearchResult, self.result(job_id=2))
        with self.assertRaises(IntegrityError):
            self.add(QualityIssue, dict(
                job_id=2, page_attempt_id=1, issue_code="COUNT_MISMATCH",
                severity="error", message="Wrong job for page",
            ))
        self.add(QualityIssue, dict(
            job_id=2, issue_code="MISSING_PAGE", severity="error",
            message="No accepted response yet",
        ))


if __name__ == "__main__":
    unittest.main()
