import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from brapi_client import BrapiClient


class FakeResponse:
    def __init__(self, payload=None, status_code=200):
        self.payload = payload or {}
        self.status_code = status_code

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"HTTP {self.status_code}")


class BrapiDolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.reference = date(2026, 12, 10)
        self.timestamp = int(datetime(2026, 12, 10, tzinfo=timezone.utc).timestamp())

    def tearDown(self):
        self.temp.cleanup()

    def test_no_key_does_not_call_api(self):
        calls = []
        client = BrapiClient(api_key="", data_dir=self.temp.name, http_get=lambda *a, **k: calls.append(a))
        self.assertIsNone(client.get_dol_close(self.reference))
        self.assertEqual(calls, [])
        self.assertEqual(client.last_error, "missing_api_key")

    def test_selects_most_liquid_active_dol_and_uses_close_not_settlement(self):
        calls = []

        def fake_get(url, params=None, headers=None, timeout=None):
            calls.append((url, params, headers, timeout))
            self.assertEqual(timeout, 15)
            self.assertEqual(headers.get("Authorization"), "Bearer test-token")
            if url.endswith("/futures/list"):
                return FakeResponse({"futures": [
                    {"symbol": "DOLF27", "expirationDate": "2027-01-04", "lastTradeDate": "2027-01-04"},
                    {"symbol": "DOLG27", "expirationDate": "2027-02-01", "lastTradeDate": "2027-02-01"},
                ], "pagination": {"totalPages": 1}})
            if url.endswith("/futures/quote"):
                return FakeResponse({"quotes": [
                    {"symbol": "DOLF27", "date": self.timestamp, "trades": 100, "volume": 1000},
                    {"symbol": "DOLG27", "date": self.timestamp, "trades": 250, "volume": 2000},
                ]})
            if url.endswith("/futures/historical"):
                self.assertEqual(params["symbol"], "DOLG27")
                return FakeResponse({"future": {"history": [
                    {"date": self.timestamp, "close": 5800.5, "settlement": 5802.0, "trades": 250, "volume": 2000}
                ]}})
            self.fail(f"unexpected endpoint: {url}")

        client = BrapiClient(api_key="test-token", data_dir=self.temp.name, http_get=fake_get)
        result = client.get_dol_close(self.reference)
        self.assertIsNotNone(result)
        self.assertEqual(result["symbol"], "DOLG27")
        self.assertEqual(result["close"], 5800.5)
        self.assertEqual(result["settlement"], 5802.0)
        self.assertIn("close (last trade)", result["source"])
        self.assertIn("settlement (adjustment, separate)", result["source"])
        self.assertEqual(len(calls), 3)
        self.assertTrue((Path(self.temp.name) / "brapi_cache.json").exists())

    def test_rejects_quote_from_wrong_session(self):
        def fake_get(url, params=None, headers=None, timeout=None):
            if url.endswith("/futures/list"):
                return FakeResponse({"futures": [
                    {"symbol": "DOLF27", "expirationDate": "2027-01-04", "lastTradeDate": "2027-01-04"}
                ]})
            if url.endswith("/futures/quote"):
                return FakeResponse({"quotes": [
                    {"symbol": "DOLF27", "date": self.timestamp - 86400, "trades": 10, "volume": 10}
                ]})
            self.fail(f"unexpected endpoint: {url}")

        client = BrapiClient(api_key="test-token", data_dir=self.temp.name, http_get=fake_get)
        self.assertIsNone(client.get_dol_close(self.reference))
        self.assertEqual(client.last_error, "no_liquid_dol_quote_for_reference_date")

    def test_auth_error_is_not_hidden_by_cache(self):
        def fake_get(url, **kwargs):
            return FakeResponse(status_code=403)

        client = BrapiClient(api_key="test-token", data_dir=self.temp.name, http_get=fake_get)
        self.assertIsNone(client._get("futures/list", {"asset": "DOL"}, 60))
        self.assertEqual(client.last_error, "http_403")


if __name__ == "__main__":
    unittest.main()
