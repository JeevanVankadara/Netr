"""Deterministic HTTP failures and real SQLite resume/atomicity tests."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from sqlalchemy import func, select

from part2.crawler.api_client import APIClient, RequestFailed, retry_after
from part2.crawler.crawler import Crawler, validate_page
from part2.crawler.api_client import ResponseError
from part2.database import initialize_database, session_scope
from part2.models import CrawlRun, QualityIssue, SearchJob, SearchPage, SearchResult


STORES = [{"store_id": "S01", "name": "Test", "city": "Bengaluru", "lat": 12, "lng": 77}]
KEYWORDS = [{"keyword": "protein bar", "monthly_searches": 92000}]


def payload(page=1, total=10, **changes):
    return dict(
        store_id="S01", keyword="protein bar", day="2026-11-05", page=page,
        total=total, has_next=page * 8 < total,
        results=[dict(position=i, product_id=f"P{i}", title="Bar", brand="Peakfuel",
                      price=80, mrp=100, in_stock=True, sponsored=i == 1)
                 for i in range((page - 1) * 8 + 1, min(page * 8, total) + 1)],
    ) | changes


class Response:
    def __init__(self, body, code=200, headers=None):
        self.body = json.dumps(body).encode() if not isinstance(body, bytes) else body
        self.code, self.headers = code, headers or {}

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


class FakeHTTP:
    def __init__(self, search=None):
        self.search = search or (lambda page: Response(payload(page)))
        self.pages, self.urls = [], []

    def __call__(self, request, timeout):
        self.urls.append(request.full_url)
        url = urlparse(request.full_url)
        if url.path == "/v1/stores":
            return Response({"stores": STORES})
        if url.path == "/v1/keywords":
            return Response({"keywords": KEYWORDS})
        params = parse_qs(url.query)
        page = int(params["page"][0])
        self.pages.append(page)
        return self.search(page)


class CrawlerTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.engine = initialize_database(Path(self.temp.name) / "crawl.db")
        self.http = FakeHTTP()
        self.sleeps = []
        self.client = APIClient(opener=self.http, interval=0, max_attempts=2, sleep=self.sleeps.append)
        self.crawler = Crawler(self.engine, self.client)

    def tearDown(self):
        self.engine.dispose()
        self.temp.cleanup()

    def run_crawl(self, **kwargs):
        return self.crawler.run("2026-11-05", "2026-11-05", **kwargs)

    def count(self, model):
        with self.engine.connect() as conn:
            return conn.scalar(select(func.count()).select_from(model))

    def test_complete_collection_and_explicit_resume_skips_completed(self):
        result = self.run_crawl()
        self.assertEqual(result["status"], "completed")
        self.assertEqual(self.http.pages, [1, 2])
        self.assertEqual(self.count(SearchResult), 10)
        self.run_crawl(resume_id=result["run_id"])
        self.assertEqual(self.http.pages, [1, 2])
        self.assertEqual(self.count(SearchResult), 10)

    def test_interruption_automatically_resumes_from_page_two(self):
        def interrupted(page):
            if page == 2:
                raise KeyboardInterrupt()
            return Response(payload(page))
        self.http.search = interrupted
        with self.assertRaises(KeyboardInterrupt):
            self.run_crawl()
        self.assertEqual(self.count(SearchResult), 8)
        self.http.pages.clear()
        self.http.search = lambda page: Response(payload(page))
        self.assertEqual(self.run_crawl()["status"], "completed")
        self.assertEqual(self.http.pages, [2])
        self.assertEqual(self.count(CrawlRun), 1)
        self.assertEqual(self.count(SearchResult), 10)

    def test_failed_later_page_retained_then_resumed(self):
        self.http.search = lambda page: Response(payload(page)) if page == 1 else Response({}, 502)
        self.assertEqual(self.run_crawl()["status"], "partial")
        self.assertEqual(self.count(SearchResult), 8)
        self.assertEqual(self.count(SearchPage), 3)
        self.http.pages.clear()
        self.http.search = lambda page: Response(payload(page))
        self.assertEqual(self.run_crawl()["status"], "completed")
        self.assertEqual(self.http.pages, [2])
        with session_scope(self.engine) as session:
            self.assertTrue(all(issue.resolved_at for issue in session.scalars(select(QualityIssue))))

    def test_silent_failure_retried_and_resolved(self):
        responses = [Response({"results": [], "has_next": False,
                               "store_id": "S01", "keyword": "protein bar",
                               "day": "2026-11-05", "page": 1}), Response(payload(1)), Response(payload(2))]
        self.http.search = lambda page: responses.pop(0)
        self.assertEqual(self.run_crawl()["status"], "completed")
        self.assertEqual(self.http.pages, [1, 1, 2])
        with session_scope(self.engine) as session:
            issue = session.scalars(select(QualityIssue)).one()
            self.assertEqual(issue.issue_code, "MISSING_TOTAL")
            self.assertIsNotNone(issue.resolved_at)

    def test_valid_empty_search(self):
        self.http.search = lambda page: Response(payload(total=0))
        self.assertEqual(self.run_crawl()["status"], "completed")
        self.assertEqual(self.count(SearchResult), 0)
        with session_scope(self.engine) as session:
            self.assertEqual(session.scalars(select(SearchJob)).one().expected_total, 0)

    def test_wrong_store_never_saved_as_observation(self):
        self.http.search = lambda page: Response(payload(store_id="S02"))
        self.assertEqual(self.run_crawl()["status"], "partial")
        self.assertEqual(self.count(SearchResult), 0)
        with session_scope(self.engine) as session:
            self.assertEqual(session.scalars(select(QualityIssue)).first().issue_code, "STORE_MISMATCH")

    def test_persistent_failure_does_not_block_other_jobs(self):
        # A second day must still be processed even when the first day fails.
        original = self.http.__call__
        def opener(request, timeout):
            if "2026-11-05" in request.full_url:
                return Response({}, 502)
            if "/v1/search" in request.full_url:
                page = int(parse_qs(urlparse(request.full_url).query)["page"][0])
                return Response(payload(page, day="2026-11-06"))
            return original(request, timeout)
        self.client.opener = opener
        result = self.crawler.run("2026-11-05", "2026-11-06")
        self.assertEqual(result["jobs"], {"completed": 1, "incomplete": 1})

    def test_save_failure_rolls_back_page_rows_and_checkpoint(self):
        # Fail on the first observation INSERT, after the accepted page was flushed.
        from sqlalchemy import event
        def fail_insert(conn, cursor, statement, parameters, context, executemany):
            if statement.startswith("INSERT INTO search_results"):
                raise RuntimeError("simulated disk failure")
        event.listen(self.engine, "before_cursor_execute", fail_insert)
        try:
            with self.assertRaisesRegex(RuntimeError, "disk failure"):
                self.run_crawl()
        finally:
            event.remove(self.engine, "before_cursor_execute", fail_insert)
        self.assertEqual(self.count(SearchPage), 0)
        self.assertEqual(self.count(SearchResult), 0)
        self.assertEqual(self.crawler.checkpoint.next_page(1), 1)
        self.assertEqual(self.run_crawl()["status"], "completed")

    def test_bad_total_positions_and_types_rejected(self):
        job = {"store_id": "S01", "keyword": "protein bar", "search_date": "2026-11-05"}
        bad = [payload(total=True), payload(has_next=False), payload(store_id="S02"),
               payload(results=[]), payload(page=2), payload(total=-1)]
        row = payload()
        row["results"][0]["in_stock"] = 1
        bad.append(row)
        for data in bad:
            with self.subTest(data=data), self.assertRaises(ResponseError):
                validate_page(data, job, 1, None)
        with self.assertRaises(ResponseError):
            validate_page(payload(2), job, 2, 11)

    def test_invalid_date_does_not_create_run(self):
        with self.assertRaises(ValueError):
            self.crawler.run("2026-10-01", "2026-11-05")
        self.assertEqual(self.count(CrawlRun), 0)


class ClientTests(unittest.TestCase):
    def client(self, responses):
        self.sleeps, self.attempts = [], []
        def opener(request, timeout):
            response = responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return response
        return APIClient(opener=opener, sleep=self.sleeps.append, interval=0, max_attempts=3)

    def fetch(self, client):
        return client.get_search_page("S01", "protein bar", "2026-11-05", 1,
                                      validator=lambda data: None, on_attempt=self.attempts.append)

    def test_rate_limit_respects_header_and_records_both_attempts(self):
        client = self.client([Response({}, 429, {"Retry-After": "3"}), Response(payload())])
        self.fetch(client)
        self.assertGreaterEqual(self.sleeps[0], 3)
        self.assertEqual([a.http_status for a in self.attempts], [429, 200])

    def test_timeout_server_error_then_success(self):
        client = self.client([TimeoutError("slow"), Response({}, 500), Response(payload())])
        self.fetch(client)
        self.assertEqual([a.error_code for a in self.attempts], ["NETWORK_ERROR", "HTTP_ERROR", None])

    def test_permanent_400_not_retried(self):
        client = self.client([Response({}, 400)])
        with self.assertRaises(RequestFailed):
            self.fetch(client)
        self.assertEqual(len(self.attempts), 1)

    def test_invalid_json_and_retry_exhaustion(self):
        client = self.client([Response(b"not json")] * 3)
        with self.assertRaises(RequestFailed):
            self.fetch(client)
        self.assertEqual(len(self.attempts), 3)
        self.assertTrue(all(a.error_code == "INVALID_JSON" for a in self.attempts))

    def test_retry_after_parsing(self):
        self.assertEqual(retry_after("2"), 2)
        self.assertIsNone(retry_after("nan"))
        self.assertIsNone(retry_after("bad"))

    def test_pacing(self):
        now = [0.0]
        def sleep(seconds):
            now[0] += seconds
        client = APIClient(opener=lambda *args, **kwargs: Response({"ok": True}),
                           interval=0.2, sleep=sleep, clock=lambda: now[0])
        client.get_health()
        client.get_health()
        self.assertAlmostEqual(now[0], 0.2)


if __name__ == "__main__":
    unittest.main()
