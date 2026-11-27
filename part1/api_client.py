"""Shared HTTP session, pacing, retries, and request/response handling."""

import json
import time
from urllib.parse import parse_qsl, urlsplit

import requests

from config import STORE_HEADERS


class CrawlStopped(Exception):
    """A persistent limit or auth/challenge stops the entire run."""


class CrawlSession(requests.Session):
    """Pace requests; retry only transient failures, never auth/challenges."""

    def __init__(self, delay: float):
        super().__init__()
        self.delay = delay
        self.last_request = 0.0

    def request(self, method, url, **kwargs):
        for attempt in range(3):
            time.sleep(max(0, self.delay - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            try:
                response = super().request(method, url, **kwargs)
            except (requests.Timeout, requests.ConnectionError):
                if attempt == 2:
                    raise
                print("Transient network failure; retrying.")
                time.sleep(2 ** attempt)
                continue
            if response.status_code in {401, 403} or response.headers.get("x-amzn-waf-action"):
                status = response.status_code
                response.close()
                raise CrawlStopped(f"HTTP {status}: authentication or browser challenge; refresh session before another run.")
            if response.status_code == 429 and attempt == 2:
                response.close()
                raise CrawlStopped("HTTP 429 persisted after retries; crawl stopped to respect the rate limit.")
            if response.status_code not in {429, 502, 503, 504} or attempt == 2:
                return response
            wait = response.headers.get("Retry-After")
            if wait is not None:
                # Do not retry early when a long/date-form wait is requested.
                try:
                    seconds = float(wait)
                except ValueError:
                    if response.status_code == 429:
                        response.close()
                        raise CrawlStopped("HTTP 429 requires a date-form cooldown; retry later.")
                    return response
                if not 0 <= seconds <= 30:
                    if response.status_code == 429:
                        response.close()
                        raise CrawlStopped("HTTP 429 requires a longer cooldown; retry later.")
                    return response
            else:
                seconds = (15 * (attempt + 1)) if response.status_code == 429 else 2 ** attempt
            print(f"HTTP {response.status_code}; retrying after {seconds:g}s.")
            response.close()
            time.sleep(seconds)
        raise RuntimeError("Request retry loop ended unexpectedly.")


def safe_error(error: Exception) -> str:
    if isinstance(error, requests.RequestException):
        return f"Network failure ({type(error).__name__})"
    if isinstance(error, json.JSONDecodeError):
        return "Invalid JSON in input or response"
    if isinstance(error, ValueError):
        return str(error)
    return f"Unexpected file/schema error ({type(error).__name__})"


def query_params(template: dict) -> dict:
    params = dict(parse_qsl(urlsplit(template["url"]).query))
    params.update({q["name"]: q["value"] for q in template.get("queryString", [])})
    return params


def captured_headers(request: dict) -> dict:
    """Keep session headers, but strip all previously selected stores."""
    excluded = STORE_HEADERS | {"host", "content-length", "accept-encoding", "connection"}
    headers = {
        h["name"].lower(): h["value"] for h in request["headers"]
        if not h["name"].startswith(":") and h["name"].lower() not in excluded
    }
    if "cookie" not in headers and request.get("cookies"):
        headers["cookie"] = "; ".join(
            c["name"] + "=" + c["value"] for c in request["cookies"]
        )
    return headers


def fetch_json(session: requests.Session, method: str, url: str, **kwargs) -> dict:
    response = session.request(method, url, timeout=(10, 45), allow_redirects=False, **kwargs)
    print(f"{method} {urlsplit(url).path}: HTTP {response.status_code}")
    if response.status_code != 200:
        action = response.headers.get("x-amzn-waf-action")
        if action:
            print(f"WAF action: {action}")
        raise ValueError("API call failed; inspect session validity or browser challenge. No automatic retry.")
    try:
        data = response.json()
    except ValueError:
        raise ValueError("API returned non-JSON content.") from None
    if not isinstance(data, dict):
        raise ValueError("Unexpected API response structure.")
    return data
