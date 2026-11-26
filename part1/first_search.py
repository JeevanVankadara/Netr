r"""Select an assignment address, resolve its first suggestion, and search.

HAR supplies captured request templates and session credentials only.
Address selection, coordinates, stores, and products come from live API calls.
Keep HAR files and raw responses private.
"""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import requests


BASE_URL = "https://bff-gateway.zepto.com"
SEARCH_URL = BASE_URL + "/user-search-service/api/v3/search"
LOCATION_PATHS = {"/lms/api/v2/get_page", "/api/v1/get_page"}
STORE_HEADERS = {"store_id", "storeid", "store_ids", "store_serviceability", "store_etas"}
AUTOCOMPLETE_PATH = "/api/v1/maps/place/autocomplete/"
DETAILS_PATH = "/api/v1/maps/place/details/"
ADDRESSES = {
    1: "Koramangala 5th Block, 560095",
    2: "Whitefield (ITPL Main Road), 560066",
    3: "Yelahanka New Town, 560064",
}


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
    raise ValueError("HAR must contain autocomplete, place details, location and first-page search requests.")


def query_params(template: dict) -> dict:
    params = dict(parse_qsl(urlsplit(template["url"]).query))
    params.update({q["name"]: q["value"] for q in template.get("queryString", [])})
    return params


def resolve_address(session: requests.Session, templates: dict, address: str) -> tuple[dict, dict, dict]:
    """Use Zepto's first live suggestion, followed by its place-details API."""
    template = templates["autocomplete"]
    # Retain the captured user-location bias used by Zepto's suggestions.
    params = query_params(template)
    params["place_name"] = address
    suggestions = fetch_json(
        session, "GET", BASE_URL + AUTOCOMPLETE_PATH,
        params=params, headers=captured_headers(template),
    )
    predictions = suggestions.get("predictions") or []
    if not predictions:
        raise ValueError("No address suggestions returned. No stores or products requested.")
    first = predictions[0]
    if not first.get("place_id"):
        raise ValueError("First suggestion has no place ID.")
    print(f"First suggestion: {first.get('description', '(no description)')}")
    details = fetch_json(
        session, "GET", BASE_URL + DETAILS_PATH,
        params={"place_id": first["place_id"]},
        headers=captured_headers(templates["details"]),
    )
    result = details.get("result") or {}
    point = result.get("geometry", {}).get("location", {})
    lat, lon = point.get("lat"), point.get("lng")
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        raise ValueError("First suggestion has no valid coordinates.")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Place-details coordinates are outside valid ranges.")
    selected = {
        "input_address": address,
        "suggestion_number": 1,
        "description": first.get("description"),
        "place_id": first["place_id"],
        "formatted_address": result.get("formatted_address"),
        "latitude": lat, "longitude": lon,
        "autocomplete_bias": {k: params[k] for k in ("user_latitude", "user_longitude") if k in params},
    }
    return suggestions, details, selected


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


def resolve_stores(session: requests.Session, template: dict, latitude: float, longitude: float) -> tuple[dict, dict]:
    """Call the location API with supplied coordinates, without old store headers."""
    url = urlsplit(template["url"])
    params = query_params(template)
    params.update(latitude=str(latitude), longitude=str(longitude), page_size="3")
    # Use the observed base HOME request rather than a tab-specific layout.
    params.pop("layout_id", None)
    params.pop("tab_id", None)
    data = fetch_json(
        session, "GET", BASE_URL + url.path,
        params=params, headers=captured_headers(template),
    )
    return data, store_headers_from_response(data)


def store_headers_from_response(data: dict) -> dict:
    """Build store headers from a validated API response, including a saved one."""
    info = data.get("storeServiceableInfo") or {}
    mapping = info.get("storeServiceability") or {}
    stores = mapping.get("data") or {}
    view = info.get("storeServiceabilityView") or {}
    if not isinstance(stores, dict) or not stores:
        raise ValueError("Location response has no store mapping. Search was not sent.")
    primary = [sid for sid, details in stores.items() if details.get("type") == "PRIMARY_STORE"]
    if len(primary) != 1:
        raise ValueError("Location response must identify one primary store. Search was not sent.")
    primary_id = primary[0]
    serviceable = {
        row["storeId"] for row in data.get("storeServiceableResponseV2", [])
        if row.get("serviceable") is True
    }
    if primary_id not in serviceable:
        raise ValueError("Primary store is not confirmed serviceable. Search was not sent.")
    if not set(stores).issubset(serviceable):
        raise ValueError("Store mapping and serviceability disagree. Search was not sent.")
    etas = {}
    for sid in stores:
        status = view.get(sid, {})
        if status.get("isDeliverable") is False:
            etas[sid] = -1
        elif status.get("isDeliverable") is True and isinstance(status.get("etaInMinutes"), (int, float)):
            etas[sid] = status["etaInMinutes"]
        else:
            raise ValueError("Missing delivery/ETA information. Search was not sent.")
    ids = [primary_id] + [sid for sid in stores if sid != primary_id]
    headers = {
        "store_id": primary_id, "storeid": primary_id,
        "store_ids": ",".join(ids),
        "store_serviceability": json.dumps(mapping, separators=(",", ":")),
        "store_etas": json.dumps(etas, separators=(",", ":")),
    }
    print(f"Resolved primary store: {primary_id}")
    print(f"Resolved store count: {len(ids)}")
    if not view.get(primary_id, {}).get("isDeliverable"):
        print("Primary store serves this area, but delivery is currently unavailable.")
    return headers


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


def save_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as target:
        json.dump(data, target, ensure_ascii=False, indent=2)
        target.write("\n")
    print(f"Saved: {path.resolve()}")


def top_products(data: dict, limit: int | None = 10) -> list[dict]:
    """Read ranked main-grid cards, including ads within that grid.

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
                raise ValueError("Main-grid product or rank missing; cannot report a reliable top 10.")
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
    return rows[:limit]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--har", type=Path, required=True)
    parser.add_argument("--address", type=int, choices=ADDRESSES, help="1, 2 or 3; prompt if omitted.")
    parser.add_argument("--keyword", default="protein bar", help="Search term; defaults to protein bar.")
    parser.add_argument("--output", type=Path, help="Optional new filename for the raw search response.")
    args = parser.parse_args()
    if args.address is None:
        for number, address in ADDRESSES.items():
            print(f"{number}. {address}")
        try:
            args.address = int(input("Choose address (1/2/3): ").strip())
        except (ValueError, EOFError):
            parser.error("Enter 1, 2 or 3.")
        if args.address not in ADDRESSES:
            parser.error("Enter 1, 2 or 3.")
    address = ADDRESSES[args.address]
    keyword = args.keyword.strip()
    if not keyword:
        parser.error("Keyword cannot be empty.")
    if args.output is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        args.output = Path(f"part1/private/address_{args.address}_{stamp}/response.json")
    paths = {name: args.output.with_name(args.output.stem + f"_{name}.json")
             for name in ("autocomplete", "details", "location", "selection", "top10")}
    if args.output.exists() or any(path.exists() for path in paths.values()):
        print("Output already exists. Choose a new --output filename.")
        return 1
    try:
        templates = load_templates(args.har)
        print(f"Address: {address} | Keyword: {keyword}")
        with requests.Session() as session:
            suggestions, details, selected = resolve_address(session, templates, address)
            save_json(paths["autocomplete"], suggestions)
            save_json(paths["details"], details)
            location_data, stores = resolve_stores(
                session, templates["location"], selected["latitude"], selected["longitude"],
            )
            save_json(paths["location"], location_data)
            selected.update(keyword=keyword, store_id=stores["store_id"],
                            crawled_at=datetime.now(timezone.utc).isoformat())
            save_json(paths["selection"], selected)
            results = search_products(session, templates["search"], stores, keyword)
            save_json(args.output, results)
        top10 = top_products(results)
        save_json(paths["top10"], {"products": top10})
        print("Top 10 main-grid products (including sponsored grid cards):")
        for row in top10:
            print(f"{row['position']}. {row['product']} | {row['pack_size']} | "
                  f"price(raw)={row['selling_price_raw']} | units={row['available_quantity']}")
        print(f"Page products: {results.get('pageProductCount')}")
        print("Live location lookup and search succeeded. Browser comparison is still required.")
        return 0
    except requests.RequestException as error:
        print(f"Network request failed ({type(error).__name__}).")
    except ValueError as error:
        print(str(error) if not isinstance(error, json.JSONDecodeError) else "Invalid JSON in HAR.")
    except (OSError, KeyError, TypeError, AttributeError):
        print("Could not process the file or API response. Check paths and response structure.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
