"""Assignment inputs, observed endpoints, and local storage paths."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

LOCAL = ROOT / ".local" / "zepto"

SESSION_FILE = LOCAL / "session.json"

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

KEYWORDS = [
    "protein bar", "peanut butter", "greek yogurt", "cold coffee",
    "energy drink", "dark chocolate", "muesli", "ice cream", "chips", "paneer",
]

CSV_COLUMNS = [
    "locality", "keyword", "position", "product", "brand", "sponsored",
    "price", "in stock", "units available", "store_id", "crawled_at",
]
