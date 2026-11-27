"""Search products, validate ranks, and follow every API results page."""

import hashlib
import json
from pathlib import Path

import requests

from api_client import captured_headers, fetch_json
from config import SEARCH_URL
from storage import save_json, utc_now


def search_products(
    session: requests.Session, template: dict, stores: dict, keyword: str,
    page_params: dict | None = None,
) -> dict:
    headers = captured_headers(template)
    headers.update(stores)  # Only store context from the live location response.
    payload = json.loads(template["postData"]["text"])
    if not page_params and payload.get("query", "").strip().lower() == keyword.strip().lower():
        # Preserve exact captured bytes when keyword is unchanged.
        body = template["postData"]["text"]
    else:
        payload["query"] = keyword
        if page_params:
            payload.update(page_params)
        body = json.dumps(payload, separators=(",", ":"))
    data = fetch_json(session, "POST", SEARCH_URL, headers=headers, data=body.encode("utf-8"))
    expected = set(stores["store_ids"].split(","))
    observed = set()

    def walk(value):
        if isinstance(value, dict):
            if isinstance(value.get("product"), dict) and value.get("storeId"):
                observed.add(value["storeId"])
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(data)
    if observed - expected:
        raise ValueError("Search returned products from unexpected stores; location validation failed.")
    empty_terminal = data.get("pageProductCount") == 0 and data.get("hasReachedEnd") is True
    if (not observed or not data.get("pageProductCount")) and not empty_terminal:
        raise ValueError("No store-associated products returned; search is not yet validated.")
    print("Returned product store IDs match the resolved stores.")
    return data


def extract_products(data: dict) -> list[dict]:
    """Read all ranked main-grid cards, including ads within that grid.

    Banner ads and cross-sell carousels have separate placement and are not
    assigned main-grid ranks. Do not recursively collect all product objects.
    """
    rows = []
    for widget in data.get("layout", []):
        if widget.get("widgetId") != "PRODUCT_GRID":
            continue
        items = widget.get("data", {}).get("resolver", {}).get("data", {}).get("items", [])
        for item in items:
            p = item.get("productResponse") or {}
            position = item.get("position")
            if not p or not isinstance(position, int):
                raise ValueError("Main-grid product or rank missing; cannot report reliable search ranks.")
            tags = p.get("meta", {}).get("tags") or []
            rows.append({
                "position": position + 1,
                "product": p["product"]["name"],
                "brand": p["product"].get("brand"),
                "pack_size": p.get("productVariant", {}).get("formattedPacksize"),
                "selling_price_raw": p.get("sellingPrice"),
                "available_quantity": p.get("availableQuantity"),
                "out_of_stock": p.get("outOfStock"),
                "sponsored": any(t.get("type") == "SPONSORED" for t in tags),
                "store_id": p["storeId"],
                "product_variant_id": p.get("productVariant", {}).get("id"),
            })
    rows.sort(key=lambda row: row["position"])
    if len({row["position"] for row in rows}) != len(rows):
        raise ValueError("Repeated main-grid ranks; inspect raw response.")
    return rows


def iter_search_pages(session, template, stores, keyword, raw_dir: Path,
                      start_page=0, page_params=None, last_position=0,
                      seen_pages=None):
    """Yield validated pages until the API explicitly returns hasReachedEnd=true.

    Each yield is (page_number, crawled_at, products, raw_response, warnings). The CSV
    runner decides how to store extracted rows; this module handles pagination.
    """
    page = start_page
    params = page_params
    seen_pages = set(seen_pages or ())
    consecutive_repeats = 0
    while True:
        data = search_products(session, template, stores, keyword, params)
        timestamp = utc_now()
        save_json(raw_dir / f"page_{page:04d}.json", data)
        if data.get("currentPage") != page:
            raise ValueError("Returned page differs from requested page.")
        products = extract_products(data)
        warnings = []
        if len(products) != data.get("pageProductCount"):
            raise ValueError("Parsed grid count differs from API page product count.")
        if products:
            fingerprint = hashlib.sha256(json.dumps([
                (p["product_variant_id"], p["store_id"]) for p in products
            ]).encode()).hexdigest()
            if fingerprint in seen_pages:
                consecutive_repeats += 1
                warnings.append("API repeated product-page content; occurrences retained in returned order.")
                if consecutive_repeats >= 3 and data.get("hasReachedEnd") is not True:
                    raise ValueError("API repeatedly returned identical pages without reaching the end.")
            else:
                consecutive_repeats = 0
            seen_pages.add(fingerprint)
            api_positions = [p["position"] for p in products]
            ordered_positions = list(range(last_position + 1, last_position + len(products) + 1))
            if api_positions != ordered_positions:
                warnings.append("API position metadata reset or skipped ranks; CSV uses cumulative result order.")
            for product, position in zip(products, ordered_positions):
                product["api_position"] = product["position"]
                product["position"] = position
            last_position += len(products)
        for warning in warnings:
            print(f"Page {page} warning: {warning}")
        yield page, timestamp, products, data, warnings
        if data.get("hasReachedEnd") is True:
            return
        params = data.get("nextPageParams")
        if not isinstance(params, dict) or set(params) - {"pageNumber", "filterMode"}:
            raise ValueError("Missing or unrecognized pagination parameters; search is incomplete.")
        next_page = params.get("pageNumber")
        if not isinstance(next_page, int) or next_page <= page:
            raise ValueError("Pagination did not advance; search is incomplete.")
        page = next_page
