"""Resolve an address to its first suggestion, coordinates, and serving stores."""

import json
from urllib.parse import urlsplit

import requests

from api_client import captured_headers, fetch_json, query_params
from config import AUTOCOMPLETE_PATH, BASE_URL, DETAILS_PATH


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
    # The legacy list can omit tertiary stores that the detailed view confirms
    # as serviceable. Validate the complete mapping against both API structures.
    serviceable.update(sid for sid, status in view.items() if status.get("serviceable") is True)
    if any(view.get(sid, {}).get("serviceable") is False for sid in stores):
        raise ValueError("Mapped store is explicitly unserviceable. Search was not sent.")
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
