"""Hand-calculated slot shares and paired comparisons on real SQLite fixtures."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from sqlalchemy import update

from part2.analytics import build_analytics_report
from part2.crawler.api_client import Attempt
from part2.crawler.checkpoint import Checkpoint
from part2.database import initialize_database, session_scope
from part2.models import QualityIssue, SearchJob
from part2.models.base import utc_now


STORES = [dict(store_id="S01", name="Test store", city="Bengaluru", lat=12, lng=77)]
KEYWORDS = [dict(keyword="high", monthly_searches=100), dict(keyword="low", monthly_searches=10)]


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.path = Path(self.temp.name) / "analytics.db"
        self.engine = initialize_database(self.path)
        self.checkpoint = Checkpoint(self.engine)
        self.run_id = self.checkpoint.create_run("http://example.test", "2026-11-01", "2026-11-02",
                                                 STORES, KEYWORDS, {})
        self.jobs = self.checkpoint.pending_jobs(self.run_id)
        for job in self.jobs:
            count = {("2026-11-01", "high"): 4, ("2026-11-01", "low"): 0,
                     ("2026-11-02", "high"): 2, ("2026-11-02", "low"): 8}[(job["search_date"], job["keyword"])]
            self.save(job, self.data(job, count))
        self.checkpoint.finish_run(self.run_id)

    def tearDown(self):
        self.engine.dispose()
        self.temp.cleanup()

    def data(self, job, count, total=8):
        rows = []
        for i in range(1, min(total, 8) + 1):
            peak = i <= count
            stock = True
            if job["search_date"] == "2026-11-02":
                if i == 1 and job["keyword"] == "high":
                    stock = False
                if i == 2:
                    stock = False
            rows.append(dict(position=i, product_id=f"P{i}", title=f"Bar {i}",
                             brand="Peakfuel" if peak else "Brawn", price=80, mrp=100,
                             in_stock=stock, sponsored=i in (1, 5)))
        return dict(store_id=job["store_id"], keyword=job["keyword"], day=job["search_date"],
                    page=1, total=total, has_next=total > 8, results=rows)

    def save(self, job, data):
        self.checkpoint.record_attempt(job["job_id"], data["page"], Attempt(
            requested_at=utc_now(), received_at=utc_now(), http_status=200,
            response_body=json.dumps(data), data=data,
        ))

    def report(self, **kwargs):
        return build_analytics_report(self.path, start_date="2026-11-02", end_date="2026-11-02", **kwargs)

    def test_weighted_visibility_and_separate_ad_denominators(self):
        report = self.report()
        for channel, numerator, denominator in (("overall", 280, 880), ("organic", 160, 660), ("sponsored", 120, 220)):
            metric = report["visibility"][channel]
            self.assertEqual(metric["weighted_brand_slots"], numerator)
            self.assertEqual(metric["weighted_total_slots"], denominator)
            self.assertAlmostEqual(metric["share_percent"], 100 * numerator / denominator)
        # Out-of-stock products still occupy visible slots.
        self.assertEqual(report["visibility"]["overall"]["brand_slots"], 10)

    def test_hand_calculated_comparison_and_priority(self):
        report = self.report()
        comp = report["comparison"]
        self.assertTrue(comp["available"])
        self.assertEqual(comp["matched_pairs"], 2)
        self.assertEqual(comp["paired_coverage_percent"], 100)
        self.assertAlmostEqual(comp["visibility"]["overall"]["change_pp"], 100 * (280-400)/880)
        self.assertEqual(report["by_keyword"][0]["keyword"], "high")
        self.assertEqual(report["by_keyword"][0]["organic_weighted_slot_loss"], 200)
        self.assertEqual(report["investigations"][0]["kind"], "organic_visibility_loss")

    def test_competitor_shares_sum_to_100_per_channel(self):
        report = self.report()
        for channel in ("overall", "organic", "sponsored"):
            self.assertAlmostEqual(sum(row["visibility"][channel]["share_percent"] for row in report["competitors"]), 100)
        brawn = next(row for row in report["competitors"] if row["brand"] == "Brawn")
        self.assertAlmostEqual(brawn["comparison"]["overall"]["change_pp"], 100*(400-280)/880)

    def test_stock_deduplication_conflicts_and_matched_product_comparison(self):
        report = self.report()
        stock = report["stock"]
        self.assertEqual(stock["observed_product_store_days"], 8)
        self.assertEqual(stock["conflicting"], 1)
        self.assertEqual(stock["out_of_stock"], 1)
        self.assertEqual(stock["consistent_product_store_days"], 7)
        self.assertAlmostEqual(stock["availability_percent"], 600/7)
        self.assertEqual(len(report["stock_issues"]), 2)
        comp = report["comparison"]["stock"]
        self.assertEqual(comp["matched_product_store_day_pairs"], 3)
        self.assertAlmostEqual(comp["change_pp"], 200/3 - 100)
        issue = next(row for row in report["stock_issues"] if row["product_id"] == "P2")
        self.assertEqual(issue["observed_out_of_stock_days"], 1)
        self.assertEqual(issue["related_keywords"], ["high", "low"])

    def test_untrusted_previous_job_is_removed_from_both_comparison_sides(self):
        job = next(j for j in self.jobs if j["keyword"] == "high" and j["search_date"] == "2026-11-01")
        with session_scope(self.engine) as session:
            session.add(QualityIssue(job_id=job["job_id"], issue_code="TEST", severity="error", message="Untrusted"))
        report = self.report()
        self.assertEqual(report["comparison"]["matched_pairs"], 1)
        self.assertEqual(report["comparison"]["paired_coverage_percent"], 50)
        self.assertEqual(report["comparison"]["visibility"]["overall"]["current"]["share_percent"], 100)
        self.assertEqual(report["comparison"]["visibility"]["overall"]["previous"]["share_percent"], 0)
        self.assertEqual(report["coverage"]["trusted_searches"], 2)

    def test_pending_day_stays_a_gap(self):
        with session_scope(self.engine) as session:
            session.execute(update(SearchJob).where(SearchJob.search_date == "2026-11-02").values(status="pending"))
        report = self.report()
        self.assertEqual(report["coverage"]["coverage_percent"], 0)
        self.assertIsNone(report["visibility"]["overall"]["share_percent"])
        self.assertIsNone(report["trend"][0]["visibility"]["organic"]["share_percent"])
        self.assertEqual(report["stock"]["observed_product_store_days"], 0)
        self.assertFalse(report["comparison"]["available"])

    def test_filters_and_unknown_scope(self):
        report = self.report(keyword="high", city="Bengaluru", store_id="S01")
        self.assertEqual(report["coverage"]["expected_searches"], 1)
        self.assertEqual(report["visibility"]["overall"]["share_percent"], 25)
        self.assertEqual(report["by_store"][0]["city"], "Bengaluru")
        empty = self.report(city="Unknown")
        self.assertIsNone(empty["coverage"]["coverage_percent"])
        self.assertIsNone(empty["visibility"]["overall"]["share_percent"])
        self.assertEqual(empty["stock_observations"], [])

    def test_default_period_and_missing_previous_period(self):
        report = build_analytics_report(self.path)
        self.assertEqual(report["scope"]["start_date"], "2026-11-01")
        self.assertEqual(report["scope"]["end_date"], "2026-11-02")
        self.assertFalse(report["comparison"]["available"])
        self.assertIn("outside", report["comparison"]["reason"])

    def test_multiple_runs_not_combined_and_read_only(self):
        second = self.checkpoint.create_run("http://example.test", "2026-11-01", "2026-11-02", STORES, KEYWORDS, {})
        before = self.path.read_bytes()
        original = self.report(run_id=self.run_id)
        latest = self.report()
        self.assertEqual(original["visibility"]["overall"]["weighted_total_slots"], 880)
        self.assertEqual(latest["run"]["run_id"], second)
        self.assertEqual(latest["coverage"]["trusted_searches"], 0)
        self.assertEqual(before, self.path.read_bytes())

    def test_zero_weight_has_no_denominator(self):
        with session_scope(self.engine) as session:
            session.execute(update(SearchJob).values(monthly_searches=0))
        report = self.report()
        self.assertIsNone(report["visibility"]["overall"]["share_percent"])
        self.assertEqual(report["coverage"]["coverage_percent"], 100)

    def test_measured_empty_search_is_covered_with_no_visibility_or_stock(self):
        rid = self.checkpoint.create_run("http://example.test", "2026-11-02", "2026-11-02", STORES, KEYWORDS[:1], {})
        job = self.checkpoint.pending_jobs(rid)[0]
        self.save(job, self.data(job, 0, total=0))
        report = self.report()
        self.assertEqual(report["coverage"]["coverage_percent"], 100)
        self.assertEqual(report["coverage"]["valid_empty_searches"], 1)
        self.assertIsNone(report["visibility"]["overall"]["share_percent"])
        self.assertIsNone(report["stock"]["availability_percent"])

    def test_second_page_counts_for_stock_but_not_first_screen_visibility(self):
        rid = self.checkpoint.create_run("http://example.test", "2026-11-02", "2026-11-02", STORES, KEYWORDS[:1], {})
        job = self.checkpoint.pending_jobs(rid)[0]
        self.save(job, self.data(job, 0, total=9))
        # Until page 2 is saved, even the accepted first page is excluded.
        partial = self.report()
        self.assertEqual(partial["coverage"]["trusted_searches"], 0)
        self.assertIsNone(partial["visibility"]["overall"]["share_percent"])
        second = self.data(job, 0, total=9)
        second.update(page=2, has_next=False, results=[dict(
            position=9, product_id="P9", title="Ninth bar", brand="Peakfuel", price=80,
            mrp=100, in_stock=False, sponsored=False,
        )])
        self.save(job, second)
        report = self.report()
        self.assertEqual(report["visibility"]["overall"]["share_percent"], 0)
        self.assertEqual(report["stock"]["availability_percent"], 0)
        self.assertEqual(report["stock"]["observed_product_store_days"], 1)

    def test_no_ad_slots_means_sponsored_share_unavailable(self):
        rid = self.checkpoint.create_run("http://example.test", "2026-11-02", "2026-11-02", STORES, KEYWORDS[:1], {})
        job = self.checkpoint.pending_jobs(rid)[0]
        data = self.data(job, 8)
        for row in data["results"]:
            row["sponsored"] = False
        self.save(job, data)
        report = self.report()
        self.assertEqual(report["visibility"]["organic"]["share_percent"], 100)
        self.assertIsNone(report["visibility"]["sponsored"]["share_percent"])

    def test_cli_json_export_and_date_validation(self):
        result = subprocess.run([
            sys.executable, "-m", "part2.main", "analytics", "--database", str(self.path),
            "--start-date", "2026-11-02", "--end-date", "2026-11-02", "--format", "json",
        ], text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["visibility"]["overall"]["weighted_brand_slots"], 280)
        with self.assertRaises(ValueError):
            build_analytics_report(self.path, start_date="2026-10-01")


if __name__ == "__main__":
    unittest.main()
