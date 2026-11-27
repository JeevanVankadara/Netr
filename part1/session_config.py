"""Import browser request templates and maintain local session credentials."""

import json
import shlex
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from api_client import captured_headers
from config import AUTOCOMPLETE_PATH, BASE_URL, DETAILS_PATH, LOCATION_PATHS, SEARCH_URL, SESSION_FILE


def load_templates(har_path: Path) -> dict:
    """Read request shapes, never the captured product/store responses."""
    with har_path.open(encoding="utf-8-sig") as source:
        entries = json.load(source)["log"]["entries"]
    templates = {}
    for entry in reversed(entries):
        request = entry["request"]
        if entry["response"]["status"] != 200:
            continue
        url = urlsplit(request["url"])
        if url.scheme != "https" or url.netloc != "bff-gateway.zepto.com":
            continue
        if request["method"] == "GET":
            for name, paths in {
                "location": LOCATION_PATHS,
                "autocomplete": {AUTOCOMPLETE_PATH},
                "details": {DETAILS_PATH},
            }.items():
                if name not in templates and url.path in paths:
                    templates[name] = request
        if "search" not in templates and request["method"] == "POST" and request["url"] == SEARCH_URL:
            payload = json.loads(request.get("postData", {}).get("text", "{}"))
            if payload.get("mode") == "AUTOSUGGEST" and payload.get("pageNumber") == 0:
                templates["search"] = request
        if len(templates) == 4:
            return templates
    if "search" in templates:
        return templates
    raise ValueError("HAR must contain a successful first-page product search request.")


def parse_curl(source: str) -> tuple[str, dict]:
    """Read one Chrome cURL (bash) command as data; never execute it."""
    source = source.lstrip("\ufeff").replace("\\\r\n", " ").replace("\\\n", " ")
    try:
        tokens = shlex.split(source, posix=True)
    except ValueError:
        raise ValueError("Invalid cURL quoting. Copy as cURL (bash), not cmd or PowerShell.") from None
    if not tokens or tokens.pop(0) not in {"curl", "curl.exe"}:
        raise ValueError("Expected one copied cURL (bash) request.")
    url = body = method = None
    headers = {}
    i = 0
    options = {"-H", "--header", "-b", "--cookie", "-X", "--request", "--data", "--data-raw", "--data-binary", "--url"}
    while i < len(tokens):
        token = tokens[i]
        if token in options:
            i += 1
            if i >= len(tokens):
                raise ValueError("Incomplete cURL option.")
            value = tokens[i]
            if token in {"-H", "--header"}:
                if ":" not in value:
                    raise ValueError("Invalid copied header.")
                key, content = value.split(":", 1)
                headers[key.lower().strip()] = content.strip()
            elif token in {"-b", "--cookie"}:
                if "=" not in value:
                    raise ValueError("Expected literal cookies, not a filename.")
                headers["cookie"] = value
            elif token in {"-X", "--request"}:
                method = value.upper()
            elif token == "--url":
                url = value
            else:
                if value.startswith("@"):
                    raise ValueError("External body files are not supported.")
                body = value
        elif token in {"--compressed", "--globoff"}:
            pass
        elif token.startswith("https://") and url is None:
            url = token
        else:
            raise ValueError("Unsupported cURL syntax; copy a single cURL (bash) request.")
        i += 1
    parts = urlsplit(url or "")
    if parts.scheme != "https" or parts.netloc != "bff-gateway.zepto.com":
        raise ValueError("Only the observed Zepto API host is accepted.")
    endpoints = {AUTOCOMPLETE_PATH: "autocomplete", DETAILS_PATH: "details"}
    endpoints.update({path: "location" for path in LOCATION_PATHS})
    endpoints[urlsplit(SEARCH_URL).path] = "search"
    kind = endpoints.get(parts.path)
    if kind is None:
        raise ValueError("Copy an autocomplete, details, get_page or search request.")
    method = method or ("POST" if body is not None else "GET")
    if method != ("POST" if kind == "search" else "GET"):
        raise ValueError("Unexpected method for this endpoint.")
    if any("\n" in v or "\r" in v for v in headers.values()):
        raise ValueError("Unexpected newline in copied headers.")
    if kind == "search":
        payload = json.loads(body or "{}")
        if payload.get("mode") != "AUTOSUGGEST" or payload.get("pageNumber") != 0:
            raise ValueError("Copy the first-page AUTOSUGGEST search request returning products.")
    template = {
        "method": method, "url": url,
        "headers": [{"name": k, "value": v} for k, v in headers.items()],
        "queryString": [{"name": k, "value": v} for k, v in parse_qsl(parts.query)],
    }
    if body is not None:
        template["postData"] = {"text": body}
    return kind, template


def with_location_requests(templates: dict) -> dict:
    """Build known location requests using the supplied browser search session.

    Only the address/place ID/coordinates are filled at runtime. No saved
    product response, target coordinate, or selected store is used here.
    """
    if "search" not in templates:
        return templates
    headers = captured_headers(templates["search"])
    # These GET endpoints were observed without search-only body/auth flags.
    for key in ("content-type", "x-without-bearer"):
        headers.pop(key, None)
    header_list = [{"name": k, "value": v} for k, v in headers.items()]
    generated = {
        "autocomplete": {"method": "GET", "url": BASE_URL + AUTOCOMPLETE_PATH,
                         "headers": header_list, "queryString": []},
        "details": {"method": "GET", "url": BASE_URL + DETAILS_PATH,
                    "headers": header_list, "queryString": []},
        "location": {"method": "GET", "url": BASE_URL + "/lms/api/v2/get_page",
                     "headers": header_list, "queryString": [
                         {"name": "page_type", "value": "HOME"},
                         {"name": "version", "value": "v2"},
                         {"name": "show_new_eta_banner", "value": "true"},
                         {"name": "page_size", "value": "3"},
                         {"name": "enforce_platform_type", "value": "DESKTOP"},
                     ]},
    }
    # All endpoints share the newly supplied session. Rebuild the GET templates
    # when the search credentials change, rather than keeping expired tokens.
    return {**templates, **generated}


def configure(args) -> dict:
    templates = {}
    if SESSION_FILE.exists():
        templates = json.loads(SESSION_FILE.read_text(encoding="utf-8"))["templates"]
    if args.har:
        templates = load_templates(args.har)
    if args.import_stdin:
        if sys.stdin.isatty():
            raise ValueError("Use Get-Clipboard -Raw piped into --import-stdin.")
        kind, template = parse_curl(sys.stdin.read())
        templates[kind] = template
        print(f"Imported {kind}; credentials are not displayed.")
    templates = with_location_requests(templates)
    if args.har or args.import_stdin:
        SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
        temporary = SESSION_FILE.with_suffix(".tmp")
        temporary.write_text(json.dumps({"templates": templates}, indent=2) + "\n", encoding="utf-8")
        temporary.replace(SESSION_FILE)
        print("Saved request configuration locally. Credential validity is not yet checked.")
    missing = {"search"} - templates.keys()
    if missing:
        message = "Still needed: " + ", ".join(sorted(missing))
        if not args.configure_only:
            raise ValueError(message + ". Import one fresh successful product-search request before running.")
        print(message)
    return templates
