"""Coverage uses saved evidence, separates missing/empty, and never writes data."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from sqlalchemy import update

from part2.checks import build_coverage_report
from part2.crawler.api_client import APIClient
from part2.crawler.checkpoint import Checkpoint
from part2.crawler.crawler import Crawler
from part2.database import initialize_database, session_scope
from part2.models import QualityIssue, SearchResult
from part2.tests.test_crawler import FakeHTTP, KEYWORDS, Response, STORES, payload


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.path = Path(self.temp.name) / "coverage.db"
        self.engine = initialize_database(self.path)
        self.http = FakeHTTP()
        self.client = APIClient(opener=self.http, interval=0, max_attempts=2, sleep=lambda _: None)
        self.crawler = Crawler(self.engine, self.client)

    def tearDown(self):
        self.engine.dispose()
        self.temp.cleanup()

    def crawl(self):
        return self.crawler.run("2026-11-05", "2026-11-05")

    def report(self, **kwargs):
        return build_coverage_report(self.path, **kwargs)

    def test_complete_and_valid_empty_searches(self):
        self.http.search = lambda page: Response(payload(total=0))
        self.crawl()
        report = self.report()
        self.assertEqual(report["summary"]["coverage_percent"], 100)
        self.assertEqual(report["summary"]["valid_empty_searches"], 1)
        self.assertEqual(report["summary"]["trusted_observations"], 0)
        self.assertTrue(report["checks"]["passed"])

    def test_partial_page_not_trusted_and_failure_details_present(self):
        self.http.search = lambda page: Response(payload(page)) if page == 1 else Response({}, 502)
        self.crawl()
        report = self.report()
        self.assertEqual(report["summary"]["coverage_percent"], 0)
        self.assertEqual(report["summary"]["trusted_observations"], 0)
        self.assertEqual(report["summary"]["saved_observations"], 8)
        self.assertEqual(report["gaps"][0]["last_http_status"], 502)
        self.assertEqual(report["gaps"][0]["failed_page"], 2)
        self.assertEqual(report["summary"]["valid_empty_searches"], 0)
        self.assertTrue(report["checks"]["passed"])

    def test_latest_run_and_explicit_run_do_not_mix_collections(self):
        self.crawl()
        self.crawler.run("2026-11-05", "2026-11-05", fresh=True)
        self.assertEqual(self.report()["run"]["run_id"], 2)
        for rid in (1, 2):
            report = self.report(run_id=rid)
            self.assertEqual(report["summary"]["expected_searches"], 1)
            self.assertEqual(report["summary"]["trusted_observations"], 10)

    def test_narrow_date_filter_excludes_future_jobs(self):
        Checkpoint(self.engine).create_run(self.client.base_url, "2026-11-05", "2026-11-06",
                                           STORES, KEYWORDS, {})
        report = self.report(end_date="2026-11-05")
        self.assertEqual(report["summary"]["expected_searches"], 1)
        self.assertEqual(report["summary"]["status_counts"], {"pending": 1})
        self.assertEqual(len(report["by_date"]), 1)

    def test_filters_and_empty_scope(self):
        self.crawl()
        for filters in ({"city": "Bengaluru"}, {"store_id": "S01"}, {"keyword": "protein bar"}):
            self.assertEqual(self.report(**filters)["summary"]["trusted_searches"], 1)
        report = self.report(city="Unknown")
        self.assertEqual(report["summary"]["expected_searches"], 0)
        self.assertIsNone(report["summary"]["coverage_percent"])

    def test_resolved_retry_is_not_a_coverage_gap(self):
        responses = [Response({}, 502), Response(payload(1)), Response(payload(2))]
        self.http.search = lambda page: responses.pop(0)
        self.crawl()
        report = self.report()
        self.assertEqual(report["summary"]["resolved_issues"], 1)
        self.assertEqual(report["summary"]["unresolved_issues"], 0)
        self.assertEqual(report["gaps"], [])

    def test_corrupted_observation_excludes_completed_job(self):
        self.crawl()
        with session_scope(self.engine) as session:
            session.execute(update(SearchResult).where(SearchResult.position == 1).values(price=999))
        report = self.report()
        self.assertFalse(report["checks"]["passed"])
        self.assertEqual(report["summary"]["completed_searches"], 1)
        self.assertEqual(report["summary"]["excluded_completed_searches"], 1)
        self.assertEqual(report["trusted_job_ids"], [])
        self.assertIn("differ from raw", report["checks"]["anomalies"][0]["message"])

    def test_unresolved_blocking_issue_excludes_completed_job(self):
        self.crawl()
        with session_scope(self.engine) as session:
            session.add(QualityIssue(job_id=1, issue_code="MANUAL_CHECK", severity="error",
                                     message="Needs investigation"))
        report = self.report()
        self.assertEqual(report["summary"]["coverage_percent"], 0)
        self.assertFalse(report["checks"]["passed"])

    def test_missing_task_is_counted_and_detected(self):
        Checkpoint(self.engine).create_run(self.client.base_url, "2026-11-05", "2026-11-06",
                                           STORES, KEYWORDS, {})
        with self.engine.begin() as conn:
            conn.exec_driver_sql("DELETE FROM search_jobs WHERE search_date='2026-11-06'")
        report = self.report()
        self.assertEqual(report["summary"]["expected_searches"], 2)
        self.assertEqual(report["summary"]["status_counts"]["missing_job"], 1)
        self.assertEqual(report["checks"]["missing_job_count"], 1)
        self.assertFalse(report["checks"]["passed"])

    def test_report_does_not_change_database(self):
        self.crawl()
        before = self.path.read_bytes()
        self.report()
        self.assertEqual(self.path.read_bytes(), before)

    def test_missing_database_run_and_invalid_dates(self):
        missing = self.path.parent / "missing.db"
        with self.assertRaises(ValueError):
            build_coverage_report(missing)
        self.assertFalse(missing.exists())
        self.crawl()
        for kwargs in ({"run_id": 100}, {"end_date": "2026-11-04"}, {"start_date": "bad"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.report(**kwargs)

    def test_cli_json_export(self):
        self.crawl()
        output = self.path.parent / "report.json"
        result = subprocess.run([
            sys.executable, "-m", "part2.main", "report", "--database", str(self.path),
            "--format", "json", "--output", str(output),
        ], text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), json.loads(output.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
