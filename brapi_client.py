# -*- coding: utf-8 -*-
"""brapi.dev EOD futures client for the CHARRAL DOL full-size contract.

BRAPI_API_KEY may come from the process environment or a server-only secret file.
Cache files contain public JSON responses only; credentials are never cached.
"""
import hashlib
import json
import os
import threading
from datetime import date, datetime, timezone
from pathlib import Path

import requests


UTC = timezone.utc
BASE_URL = "https://brapi.dev/api/v2"
DEFAULT_HEADERS = {"User-Agent": "CHARRAL/1.0 market-data collector"}
TIMEOUT_SECONDS = 15


class BrapiClient:
    def __init__(self, api_key=None, data_dir=None, http_get=None):
        self.api_key = (api_key if api_key is not None else os.getenv("BRAPI_API_KEY", "")).strip()
        self.secret_file = Path(data_dir or ".") / "secrets" / "brapi_api_key"
        self.cache_file = Path(data_dir or ".") / "brapi_cache.json"
        self.http_get = http_get or requests.get
        self._lock = threading.Lock()
        self._cache = self._load_cache()
        self.last_error = None
        self._warned_missing_key = False

    def _load_cache(self):
        try:
            value = json.loads(self.cache_file.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError, TypeError):
            return {}

    def _save_cache(self):
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            temp = self.cache_file.with_suffix(self.cache_file.suffix + ".tmp")
            temp.write_text(
                json.dumps(self._cache, ensure_ascii=True, separators=(",", ":")),
                encoding="utf-8",
            )
            temp.replace(self.cache_file)
        except OSError as exc:
            print(f"[brapi] cache write unavailable: {type(exc).__name__}", flush=True)

    @staticmethod
    def _cache_key(path, params):
        raw = json.dumps(
            {"path": path, "params": sorted((params or {}).items())},
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _get_api_key(self):
        if self.api_key:
            return self.api_key
        try:
            return self.secret_file.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def _get(self, path, params, ttl_seconds, allow_stale_on_transient=True):
        api_key = self._get_api_key()
        if not api_key:
            if not self._warned_missing_key:
                print("[brapi] BRAPI_API_KEY missing; Pro DOL futures disabled", flush=True)
                self._warned_missing_key = True
            self.last_error = "missing_api_key"
            return None

        key = self._cache_key(path, params)
        entry = self._cache.get(key)
        now = datetime.now(UTC)
        if entry:
            try:
                cached_at = datetime.fromisoformat(entry["cachedAt"])
                if (now - cached_at).total_seconds() <= ttl_seconds:
                    self.last_error = None
                    return entry["payload"]
            except (KeyError, TypeError, ValueError):
                entry = None

        headers = dict(DEFAULT_HEADERS)
        headers["Authorization"] = f"Bearer {api_key}"
        try:
            response = self.http_get(
                f"{BASE_URL}/{path.lstrip('/')}",
                params=params,
                headers=headers,
                timeout=TIMEOUT_SECONDS,
            )
            status = int(response.status_code)
            if status in (401, 403):
                self.last_error = f"http_{status}"
                print(f"[brapi] {path} HTTP {status}; check API token and Pro entitlement", flush=True)
                return None
            if 400 <= status < 500 and status != 429:
                self.last_error = f"http_{status}"
                print(f"[brapi] {path} HTTP {status}; request rejected", flush=True)
                return None
            if status == 429 or status >= 500:
                self.last_error = f"http_{status}"
                if entry and allow_stale_on_transient:
                    print(f"[brapi] {path} HTTP {status}; using cache subject to exact-date validation", flush=True)
                    return entry.get("payload")
                print(f"[brapi] {path} HTTP {status}; no eligible cache", flush=True)
                return None
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("JSON response is not an object")
        except requests.RequestException as exc:
            self.last_error = type(exc).__name__
            if entry and allow_stale_on_transient:
                print(f"[brapi] {path} unavailable ({type(exc).__name__}); cache requires exact-date validation", flush=True)
                return entry.get("payload")
            print(f"[brapi] {path} unavailable: {type(exc).__name__}", flush=True)
            return None
        except (ValueError, TypeError) as exc:
            self.last_error = "invalid_json"
            print(f"[brapi] {path} invalid payload: {type(exc).__name__}", flush=True)
            return None

        self._cache[key] = {"cachedAt": now.isoformat(), "payload": payload}
        with self._lock:
            self._save_cache()
        self.last_error = None
        return payload

    @staticmethod
    def _epoch_date(value):
        try:
            return datetime.fromtimestamp(int(value), UTC).date()
        except (TypeError, ValueError, OverflowError, OSError):
            return None

    def _list_dol_contracts(self, reference_date):
        params = {
            "asset": "DOL",
            "limit": 100,
            "sortBy": "expirationDate",
            "sortOrder": "asc",
            "page": 1,
        }
        first = self._get("futures/list", params, ttl_seconds=21600)
        if not first:
            return []
        contracts = list(first.get("futures") or [])
        pagination = first.get("pagination") or {}
        try:
            total_pages = min(max(int(pagination.get("totalPages") or 1), 1), 5)
        except (TypeError, ValueError):
            total_pages = 1
        for page in range(2, total_pages + 1):
            params["page"] = page
            extra = self._get("futures/list", params, ttl_seconds=21600)
            if extra:
                contracts.extend(extra.get("futures") or [])

        eligible = []
        for item in contracts:
            symbol = str(item.get("symbol") or "").upper()
            if not symbol.startswith("DOL") or len(symbol) != 6:
                continue
            try:
                expiry = date.fromisoformat(item["expirationDate"])
                last_trade = date.fromisoformat(item.get("lastTradeDate") or item["expirationDate"])
            except (KeyError, TypeError, ValueError):
                continue
            if expiry >= reference_date and last_trade >= reference_date:
                eligible.append({**item, "_expiry": expiry, "_last_trade": last_trade})
        return sorted(eligible, key=lambda item: (item["_expiry"], item["symbol"]))

    def get_dol_close(self, reference_date):
        """Return the EOD last-trade close and metadata for the liquid DOL contract."""
        contracts = self._list_dol_contracts(reference_date)
        if not contracts:
            self.last_error = self.last_error or "no_active_dol_contracts"
            return None

        contracts = contracts[:20]
        symbols = ",".join(item["symbol"] for item in contracts)
        quote_payload = self._get("futures/quote", {"symbols": symbols}, ttl_seconds=3600)
        if not quote_payload:
            return None

        by_symbol = {item["symbol"]: item for item in contracts}
        candidates = []
        for quote in quote_payload.get("quotes") or []:
            symbol = str(quote.get("symbol") or "").upper()
            contract = by_symbol.get(symbol)
            if not contract or self._epoch_date(quote.get("date")) != reference_date:
                continue
            try:
                trades = int(quote.get("trades") or 0)
                volume = float(quote.get("volume") or 0)
            except (TypeError, ValueError):
                continue
            if trades <= 0 and volume <= 0:
                continue
            candidates.append((trades, volume, contract["_expiry"], symbol, contract))

        if not candidates:
            self.last_error = "no_liquid_dol_quote_for_reference_date"
            print(f"[brapi] no DOL quote/liquidity for {reference_date.isoformat()}", flush=True)
            return None

        # Highest trade count wins; break ties by volume, then nearest expiry.
        selected = sorted(candidates, key=lambda row: (-row[0], -row[1], row[2], row[3]))[0]
        trades, volume, expiry, symbol, contract = selected
        history = self._get(
            "futures/historical",
            {
                "symbol": symbol,
                "startDate": reference_date.isoformat(),
                "endDate": reference_date.isoformat(),
                "sortOrder": "asc",
            },
            ttl_seconds=86400,
        )
        if not history:
            return None

        record = next(
            (
                item for item in (history.get("future") or {}).get("history") or []
                if self._epoch_date(item.get("date")) == reference_date
            ),
            None,
        )
        if not record:
            self.last_error = "exact_dol_history_date_missing"
            return None
        try:
            close = float(record["close"])
            settlement = float(record["settlement"]) if record.get("settlement") is not None else None
        except (KeyError, TypeError, ValueError):
            self.last_error = "invalid_dol_close"
            return None
        if not 3000 < close < 9000 or abs(close * 2 - round(close * 2)) > 1e-6:
            self.last_error = "dol_close_out_of_range_or_tick"
            return None

        history_trades = int(record.get("trades") or trades)
        history_volume = float(record.get("volume") or volume)
        source = (
            f"brapi Pro {symbol} | close (last trade) {reference_date:%d/%m/%Y}={close:.1f}; "
            f"settlement (adjustment, separate)={settlement:.4f}"
            if settlement is not None else
            f"brapi Pro {symbol} | close (last trade) {reference_date:%d/%m/%Y}={close:.1f}; settlement unavailable"
        )
        source += f"; trades={history_trades}; volume={history_volume:g}; expiry={expiry:%d/%m/%Y}"
        return {
            "symbol": symbol,
            "close": close,
            "settlement": settlement,
            "expirationDate": expiry.isoformat(),
            "lastTradeDate": contract["_last_trade"].isoformat(),
            "referenceDate": reference_date.isoformat(),
            "trades": history_trades,
            "volume": history_volume,
            "source": source,
        }
