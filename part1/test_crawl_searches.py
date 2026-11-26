import csv
import io
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

import crawl_searches as crawl


def page(number, position, terminal):
    return {
        "currentPage": number, "pageProductCount": 1, "totalProductCount": 2,
        "hasReachedEnd": terminal,
        "nextPageParams": {"pageNumber": number + 1, "filterMode": 1},
        "layout": [{"widgetId": "PRODUCT_GRID", "data": {"resolver": {"data": {
            "items": [{"position": position, "productResponse": {
                "product": {"name": "Example", "brand": "Example brand"},
                "productVariant": {"id": f"variant-{number}"},
                "storeId": "store", "sellingPrice": 1200,
                "outOfStock": False, "availableQuantity": 0,
                "meta": {"tags": [{"type": "SPONSORED"}]},
            }}],
        }}}}],
    }


class CrawlTests(unittest.TestCase):
    def test_resume_reads_saved_page_and_only_fetches_missing_page(self):
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=crawl.CSV_COLUMNS)
        writer.writeheader()
        record = {"pages": 0, "rows": 0}
        with tempfile.TemporaryDirectory() as temp:
            raw = Path(temp)
            (raw / "page_000.json").write_text(json.dumps(page(0, 0, False)), encoding="utf-8")
            with patch.object(crawl, "search_products", return_value=page(1, 1, True)) as fetch:
                crawl.collect_keyword(Mock(), {}, {"store_ids": "store"}, "Address", "chips", raw,
                                      writer, stream, Decimal(1), record, 10, resume=True,
                                      timestamps={("Address", "chips", "1"): "original-timestamp"})
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(fetch.call_args.args[-1]["pageNumber"], 1)
        stream.seek(0)
        rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["crawled_at"], "original-timestamp")
        self.assertEqual(record["status"], "complete")

    def test_auth_failure_stops_without_retry(self):
        response = Mock(status_code=401, headers={})
        with patch.object(crawl.requests.Session, "request", return_value=response) as request:
            with crawl.CrawlSession(0) as session:
                with self.assertRaises(crawl.CrawlStopped):
                    session.get("https://example.com")
        self.assertEqual(request.call_count, 1)

    def test_persistent_rate_limit_stops_after_bounded_retries(self):
        response = Mock(status_code=429, headers={})
        with patch.object(crawl.requests.Session, "request", return_value=response) as request, patch.object(crawl.time, "sleep"):
            with crawl.CrawlSession(0) as session:
                with self.assertRaises(crawl.CrawlStopped):
                    session.get("https://example.com")
        self.assertEqual(request.call_count, 3)

    def collect(self, pages):
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=crawl.CSV_COLUMNS)
        writer.writeheader()
        record = {"pages": 0, "rows": 0}
        with tempfile.TemporaryDirectory() as temp, patch.object(crawl, "search_products", side_effect=pages) as fetch:
            crawl.collect_keyword(Mock(), {}, {}, "Address", "chips", Path(temp), writer, stream, Decimal(100), record, 10)
        return stream, record, fetch

    def test_follows_server_pagination_and_csv_mapping(self):
        stream, record, fetch = self.collect([page(0, 0, False), page(1, 1, True)])
        self.assertEqual(fetch.call_args_list[1].args[-1], {"pageNumber": 1, "filterMode": 1})
        stream.seek(0)
        rows = list(csv.DictReader(stream))
        self.assertEqual(list(rows[0]), crawl.CSV_COLUMNS)
        self.assertEqual([r["position"] for r in rows], ["1", "2"])
        self.assertEqual(rows[0]["price"], "12")
        self.assertEqual(rows[0]["sponsored"], "yes")
        self.assertEqual(rows[0]["in stock"], "yes")
        self.assertEqual(rows[0]["units available"], "0")
        self.assertEqual(record["status"], "complete")

    def test_repeated_page_cannot_be_marked_complete(self):
        with self.assertRaisesRegex(ValueError, "overlap"):
            self.collect([page(0, 0, False), page(1, 0, True)])

    def test_missing_next_page_is_incomplete(self):
        data = page(0, 0, False)
        data.pop("nextPageParams")
        with self.assertRaisesRegex(ValueError, "no next-page"):
            self.collect([data])


if __name__ == "__main__":
    unittest.main()
