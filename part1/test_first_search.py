"""Offline checks for address choice, location isolation, and main-grid rank."""

import unittest
from unittest.mock import Mock, patch

import first_search as search


def template(path):
    return {
        "url": search.BASE_URL + path,
        "headers": [{"name": "store_id", "value": "old-store"}],
        "queryString": [],
    }


class AddressSearchTests(unittest.TestCase):
    def test_first_suggestion_controls_coordinates(self):
        templates = {
            "autocomplete": template(search.AUTOCOMPLETE_PATH),
            "details": template(search.DETAILS_PATH),
        }
        suggestions = {"predictions": [
            {"place_id": "first", "description": "First address"},
            {"place_id": "second", "description": "Second address"},
        ]}
        details = {"result": {"geometry": {"location": {"lat": 12, "lng": 77}}}}
        with patch.object(search, "fetch_json", side_effect=[suggestions, details]) as fetch:
            _, _, selected = search.resolve_address(Mock(), templates, search.ADDRESSES[1])
        self.assertEqual(fetch.call_args_list[0].kwargs["params"]["place_name"], search.ADDRESSES[1])
        self.assertEqual(fetch.call_args_list[1].kwargs["params"], {"place_id": "first"})
        self.assertEqual((selected["latitude"], selected["longitude"]), (12, 77))

    def test_stores_come_from_location_response(self):
        data = {
            "storeServiceableResponseV2": [{"storeId": "fresh-store", "serviceable": True}],
            "storeServiceableInfo": {
                "storeServiceability": {"version": "v1", "data": {
                    "fresh-store": {"type": "PRIMARY_STORE"},
                }},
                "storeServiceabilityView": {"fresh-store": {
                    "isDeliverable": True, "etaInMinutes": 7,
                }},
            },
        }
        with patch.object(search, "fetch_json", return_value=data) as fetch:
            _, headers = search.resolve_stores(Mock(), template("/lms/api/v2/get_page"), 12, 77)
        self.assertEqual(headers["store_id"], "fresh-store")
        self.assertNotIn("store_id", fetch.call_args.kwargs["headers"])
        self.assertEqual(fetch.call_args.kwargs["params"]["latitude"], "12")

    def test_no_fallback_to_old_store(self):
        with patch.object(search, "fetch_json", return_value={}):
            with self.assertRaisesRegex(ValueError, "no store mapping"):
                search.resolve_stores(Mock(), template("/lms/api/v2/get_page"), 12, 77)

    def test_grid_ranks_exclude_banners_and_cross_sell(self):
        def widget(kind, items):
            return {"widgetId": kind, "data": {"resolver": {"data": {"items": items}}}}

        def product(name):
            return {"product": {"name": name}, "storeId": "fresh-store"}

        data = {"layout": [
            widget("PREMIUM_CONTEXTUAL_ADS_V2", [product("Banner")]),
            widget("PRODUCT_GRID", [
                {"position": 1, "productResponse": product("Second")},
                {"position": 0, "productResponse": product("First")},
            ]),
            widget("HORIZONTAL_LIST", [product("Cross sell")]),
        ]}
        rows = search.top_products(data)
        self.assertEqual([row["product"] for row in rows], ["First", "Second"])
        self.assertEqual([row["position"] for row in rows], [1, 2])


if __name__ == "__main__":
    unittest.main()
