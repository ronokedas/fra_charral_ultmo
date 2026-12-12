from datetime import date, datetime, timedelta

import pytest

import app


@pytest.mark.parametrize(("now", "expected"), [
    ((2026, 12, 11, 8, 45), (date(2026, 12, 10), False)),
    ((2026, 12, 11, 9, 0), (date(2026, 12, 11), True)),
    ((2026, 12, 11, 18, 30), (date(2026, 12, 11), False)),
    ((2026, 12, 12, 10, 0), (date(2026, 12, 11), False)),
    ((2027, 2, 10, 12, 59), (date(2027, 2, 5), False)),
])
def test_wdo_session(now, expected):
    assert app.wdo_session(datetime(*now, tzinfo=app.BRT)) == expected


def test_chart_prefers_complete_session_without_wdo_parameters(monkeypatch):
    now = datetime(2026, 12, 11, 20, tzinfo=app.BRT)
    start, end = app.wdo_hours(now.date())
    timestamps = list(range(int(start.timestamp()), int(end.timestamp()), 60))
    data = {"timestamp": timestamps + [int(end.timestamp())], "indicators": {"quote": [{
        key: [value] * (len(timestamps) + 1)
        for key, value in {"open": 5.7, "high": 5.8, "low": 5.6, "close": 5.75}.items()
    }]}}
    monkeypatch.setattr(app, "_yahoo_chart_data", lambda *args: data)
    chart = app.fetch_chart_session(now.date(), now, {})
    assert len(chart["candles"]) == 570
    assert chart["candles"][-1]["time"] == timestamps[-1]
    assert chart["candles"][-1]["close"] == 5750
    assert app.chart_status(chart, now)["status"] == "closed"
    assert app.chart_status(chart, now + timedelta(days=3))["status"] == "delayed"


def test_sparse_and_future_quotes_cannot_create_a_strong_bias():
    now = datetime(2026, 12, 11, 10, tzinfo=app.BRT)
    quote = {"price": 110, "prev": 100, "hour_ago": 101, "ts": now}
    bias = app.compute_bias({"DX-Y.NYB": quote}, now, False)
    assert 0 < bias["freshPct"] < 25
    assert 0 < bias["score"] < 25
    future = app.compute_bias({"DX-Y.NYB": {**quote, "ts": now + timedelta(minutes=1)}}, now, False)
    assert future["freshPct"] == future["score"] == 0


@pytest.mark.parametrize(("score", "close", "expected"), [
    (35, 5710, "buy"),
    (-35, 5690, "sell"),
    (35, 5690, "neutral"),
    (-35, 5710, "neutral"),
    (10, 5710, "neutral"),
])
def test_outlook_requires_directional_confirmation(score, close, expected):
    now = datetime(2026, 12, 11, 11, tzinfo=app.BRT)
    last = int(now.timestamp()) - 60
    chart = {"marketOpen": True, "status": "current", "candles": [
        {"time": last - 1800, "close": 5700}, {"time": last, "close": close},
    ]}
    bias = {
        "freshPct": 80, "score": score, "concordance": 70,
        "signals": [{"group": group, "active": True, "ageMin": 3} for group in (
            "Câmbio global", "Risco", "Emergentes",
        )],
    }
    updated_at = now.strftime("%d/%m/%Y %H:%M:%S BRT")
    assert app.wdo_outlook(bias, chart, None, False, None, updated_at, now)["side"] == expected
    assert app.wdo_outlook(bias, chart, {"alert": {"level": "vermelho"}}, False, None, updated_at, now)["side"] == "wait"
    assert app.wdo_outlook(bias, chart, None, False, "offline", updated_at, now)["side"] == "wait"


def test_daily_wdo_outlook_only_uses_current_complete_wdo_history():
    candles = []
    for i in range(20):
        close = 5000 + i * 10
        day = date(2026, 11, 16) + timedelta(days=i)
        candles.append({"date": day.isoformat(), "open": close - 2, "close": close})
    expected = candles[-1]["date"]
    chart = {"candles": candles, "expectedSession": expected}
    assert app.wdo_daily_outlook(chart, datetime(2026, 12, 11, 20, tzinfo=app.BRT))["side"] == "buy"
    chart["expectedSession"] = "2026-12-11"
    assert app.wdo_daily_outlook(chart, datetime(2026, 12, 11, 20, tzinfo=app.BRT))["side"] == "wait"


def test_investing_daily_parser_accepts_complete_wdo_and_rejects_incomplete_rows(monkeypatch):
    class Response:
        text = "| 11.12.2026 | 5.775,50 | 5.747,00 | 5.777,00 | 5.742,50 | 2,02M | -0.33% |"
        def raise_for_status(self):
            pass
    monkeypatch.setattr(app.requests, "get", lambda *args, **kwargs: Response())
    app._INVESTING_CACHE.clear()
    rows = app.fetch_investing_daily("WDO", date(2026, 12, 11))
    assert rows[0]["open"] == 5747.0
    assert rows[0]["high"] == 5777.0
    assert rows[0]["low"] == 5742.5
    assert rows[0]["close"] == 5775.5
