"""Map products to CSV fields, save raw JSON, and provide UTC timestamps."""

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def csv_row(product: dict, address: str, keyword: str, crawled_at: str, divisor: Decimal) -> dict:
    price = product["selling_price_raw"]
    stock = product["out_of_stock"]
    return {
        "locality": address,
        "keyword": keyword,
        "position": product["position"],
        "product": product["product"],
        "brand": product["brand"] or "",
        "sponsored": "yes" if product["sponsored"] else "no",
        "price": "" if price is None else format(Decimal(str(price)) / divisor, "f"),
        "in stock": "" if stock is None else ("no" if stock else "yes"),
        "units available": product["available_quantity"],
        "store_id": product["store_id"],
        "crawled_at": crawled_at,
    }


def save_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as target:
        json.dump(data, target, ensure_ascii=False, indent=2)
        target.write("\n")
    print(f"Saved: {path.resolve()}")
