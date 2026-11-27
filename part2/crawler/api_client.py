"""HTTP communication, pacing and bounded retries; no database writes."""

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import http.client
import json
import math
import random
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from part2.config import (
    API_BASE_URL, MAX_ATTEMPTS, REQUEST_INTERVAL, REQUEST_TIMEOUT,
)
from part2.models.base import utc_now


class ResponseError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class RequestFailed(RuntimeError):
    """The request is permanent or its retry budget is exhausted."""


@dataclass
class Attempt:
    requested_at: str
    duration_ms: int = 0
    received_at: str | None = None
    http_status: int | None = None
    response_body: str | None = None
    retry_after_seconds: float | None = None
    data: dict | None = None
    error_code: str | None = None
    error_message: str | None = None


def retry_after(value):
    """Parse seconds or an HTTP date, ignoring invalid header values."""
    if not value:
        return None
    try:
        delay = float(value)
    except ValueError:
        try:
            delay = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return None
    return max(0.0, delay) if math.isfinite(delay) else None


class APIClient:
    def __init__(self, base_url=API_BASE_URL, timeout=REQUEST_TIMEOUT,
                 interval=REQUEST_INTERVAL, max_attempts=MAX_ATTEMPTS,
                 opener=urlopen, sleep=time.sleep, clock=time.monotonic):
        if (type(max_attempts) is not int or max_attempts < 1
                or not all(math.isfinite(x) for x in (timeout, interval))
                or timeout <= 0 or interval < 0):
            raise ValueError("Use positive timeout/attempts and nonnegative interval")
        self.base_url = base_url.rstrip("/")
        self.timeout, self.interval, self.max_attempts = timeout, interval, max_attempts
        self.opener, self.sleep, self.clock = opener, sleep, clock
        self._last_request = None

    def _request(self, path, params=None, validator=None, on_attempt=None):
        url = self.base_url + path + ("?" + urlencode(params) if params else "")
        for number in range(self.max_attempts):
            if self._last_request is not None:
                self.sleep(max(0, self.interval - (self.clock() - self._last_request)))
            self._last_request = self.clock()
            attempt = Attempt(requested_at=utc_now())
            started = self.clock()
            try:
                request = Request(url, headers={"Accept": "application/json"})
                try:
                    response = self.opener(request, timeout=self.timeout)
                except HTTPError as exc:
                    response = exc
                with response:
                    attempt.http_status = response.code
                    attempt.retry_after_seconds = retry_after(response.headers.get("Retry-After"))
                    attempt.response_body = response.read().decode("utf-8", errors="replace")
                    attempt.received_at = utc_now()
                if attempt.http_status != 200:
                    raise ResponseError("HTTP_ERROR", f"HTTP {attempt.http_status} for {path}")
                try:
                    attempt.data = json.loads(attempt.response_body)
                except ValueError as exc:
                    raise ResponseError("INVALID_JSON", "Response is not valid JSON") from exc
                if not isinstance(attempt.data, dict):
                    raise ResponseError("INVALID_STRUCTURE", "Expected a JSON object")
                if validator:
                    validator(attempt.data)
            except ResponseError as exc:
                attempt.error_code, attempt.error_message = exc.code, str(exc)
            except (URLError, OSError, http.client.HTTPException) as exc:
                attempt.error_code, attempt.error_message = "NETWORK_ERROR", str(exc)
            attempt.duration_ms = max(0, round((self.clock() - started) * 1000))
            # Persistence errors propagate; never retry an already saved page.
            if on_attempt:
                on_attempt(attempt)
            if attempt.error_code is None:
                return attempt.data
            permanent = (attempt.http_status is not None
                         and 400 <= attempt.http_status < 500
                         and attempt.http_status not in (408, 429))
            if permanent or number + 1 == self.max_attempts:
                raise RequestFailed(f"{attempt.error_code}: {attempt.error_message}")
            delay = min(2 ** number, 8) + random.uniform(0, 0.2)
            self.sleep(max(delay, attempt.retry_after_seconds or 0))

    def get_health(self):
        return self._request("/health")

    def get_stores(self):
        def validate(data):
            rows = data.get("stores")
            if not isinstance(rows, list) or not rows:
                raise ResponseError("INVALID_STORES", "Expected a nonempty stores list")
            ids = set()
            for row in rows:
                if (not isinstance(row, dict)
                        or any(not isinstance(row.get(k), str) or not row[k]
                               for k in ("store_id", "name", "city"))):
                    raise ResponseError("INVALID_STORES", "Missing store identity")
                for key, limit in (("lat", 90), ("lng", 180)):
                    if type(row.get(key)) not in (int, float) or not -limit <= row[key] <= limit:
                        raise ResponseError("INVALID_STORES", "Invalid store coordinates")
                if row["store_id"] in ids:
                    raise ResponseError("INVALID_STORES", "Duplicate store ID")
                ids.add(row["store_id"])
        return self._request("/v1/stores", validator=validate)["stores"]

    def get_keywords(self):
        def validate(data):
            rows = data.get("keywords")
            if not isinstance(rows, list) or not rows:
                raise ResponseError("INVALID_KEYWORDS", "Expected a nonempty keywords list")
            seen = set()
            for row in rows:
                if (not isinstance(row, dict) or not isinstance(row.get("keyword"), str)
                        or not row["keyword"] or row["keyword"] in seen
                        or type(row.get("monthly_searches")) is not int
                        or row["monthly_searches"] < 0):
                    raise ResponseError("INVALID_KEYWORDS", "Invalid keyword or search volume")
                seen.add(row["keyword"])
        return self._request("/v1/keywords", validator=validate)["keywords"]

    def get_search_page(self, store_id, keyword, day, page, validator, on_attempt):
        return self._request("/v1/search", {
            "store": store_id, "keyword": keyword, "day": day, "page": page,
        }, validator=validator, on_attempt=on_attempt)
