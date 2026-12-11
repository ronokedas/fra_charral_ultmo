from datetime import datetime
import json
import sqlite3

import pytest

import app
from app import BRT, evaluate_macro_alert


def make_row(name, contribution, change=0.5, age=3, active=True, stale=False):
    return {
        "name": name, "contribution": contribution, "change": change,
        "ageMin": age, "active": active, "stale": stale,
    }


def strong_rows(direction=1):
    return [
        make_row("DXY", -direction * 1.0),
        make_row("EUR/USD", -direction * 0.8),
        make_row("USD/MXN", direction * 2.0, 1.1 * direction),
        make_row("EUR/MXN", direction * 1.8, 0.9 * direction),
        make_row("EUR/BRL", direction * 1.5, 0.7 * direction),
    ]


def evaluate(rows=None, **overrides):
    values = {
        "rows": rows or strong_rows(), "score": 82, "concordance": 86,
        "fresh_pct": 96, "pair": {"score": 78}, "bcb_flag": False,
        "now_brt": datetime(2026, 12, 11, 10, 0, tzinfo=BRT),
    }
    values.update(overrides)
    return evaluate_macro_alert(**values)


def test_strong_buy_requires_full_macro_and_brazil_confirmation():
    result = evaluate()
    assert result["active"] is True
    assert result["direction"] == "buy"
    assert result["confirmations"] == ["USD/MXN", "EUR/MXN", "EUR/BRL"]


def test_strong_sell_is_classified_in_opposite_direction():
    result = evaluate(rows=strong_rows(-1), score=-82, pair={"score": -78})
    assert result["active"] is True
    assert result["direction"] == "sell"


def test_moderate_score_does_not_alert():
    result = evaluate(score=69)
    assert result["active"] is False


def test_missing_brazil_confirmation_blocks_alert():
    rows = [r for r in strong_rows() if r["name"] != "EUR/BRL"]
    result = evaluate(rows=rows)
    assert result["active"] is False


def test_stale_emerging_quote_blocks_alert():
    rows = strong_rows()
    rows[4]["ageMin"] = 16
    result = evaluate(rows=rows)
    assert result["active"] is False


def test_bcb_intervention_suspends_alert():
    result = evaluate(bcb_flag=True)
    assert result["active"] is False
    assert "BCB" in result["blockedReason"]


def test_outside_trading_window_suspends_alert():
    result = evaluate(now_brt=datetime(2026, 12, 11, 17, 31, tzinfo=BRT))
    assert result["active"] is False
    assert "janela" in result["blockedReason"]


def test_future_dated_quote_is_rejected():
    rows = strong_rows()
    rows[4]["ageMin"] = -1
    result = evaluate(rows=rows)
    assert result["active"] is False


def test_concordance_below_extreme_threshold_blocks_alert():
    result = evaluate(concordance=74)
    assert result["active"] is False


def test_freshness_below_extreme_threshold_blocks_alert():
    result = evaluate(fresh_pct=89)
    assert result["active"] is False


def test_relative_pair_below_extreme_threshold_blocks_alert():
    result = evaluate(pair={"score": 64})
    assert result["active"] is False


def test_missing_fresh_global_signal_blocks_alert():
    rows = [r for r in strong_rows() if r["name"] not in ("DXY", "EUR/USD")]
    result = evaluate(rows=rows)
    assert result["active"] is False


@pytest.fixture(autouse=True)
def enable_macro_alert_for_existing_rule_tests(monkeypatch):
    monkeypatch.setattr(app, "MACRO_ALERT_ENABLED", True)


def test_macro_alert_is_disabled_when_shadow_validation_is_default(monkeypatch):
    monkeypatch.setattr(app, "MACRO_ALERT_ENABLED", False)
    result = evaluate()
    assert result["active"] is False
    assert "valida" in result["blockedReason"]


def test_macro_snapshot_logger_persists_signal_vector_and_price_quality(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "DATA_DIR", tmp_path)
    monkeypatch.setattr(app, "_last_score_log", 0.0)
    monkeypatch.setitem(app.STATE, "price", {
        "confiavel": False, "spot": 5751.2, "spotTimestamp": "2026-12-11T13:36:44Z",
        "spotAgeSeconds": 24, "estimadoWdo": None,
        "mesa": {"stale": True},
    })
    monkeypatch.setitem(app.STATE, "quotesError", None)
    monkeypatch.setitem(app.BCB_FLAG, "active", False)
    bias = {
        "score": 82, "label": "VIES COMPRADO FORTE", "concordance": 86,
        "freshPct": 96, "pairEuropeMxn": {"score": 78},
        "macroAlert": {"active": False, "direction": None,
                        "blockedReason": "Radar em validacao historica."},
        "signals": [make_row("EUR/BRL", 1.5, 0.7)],
    }
    app.log_score(bias, "11/12/2026 10:00:00 BRT")
    app.log_score(bias, "11/12/2026 10:00:25 BRT")
    conn = sqlite3.connect(tmp_path / "sischarral.db")
    score_count = conn.execute("SELECT COUNT(*) FROM score_log").fetchone()[0]
    macro_count = conn.execute("SELECT COUNT(*) FROM macro_signal_log").fetchone()[0]
    row = conn.execute(
        "SELECT collector_at,score,pair_score,macro_active,signals_json,price_reliable,spot,mesa_stale,schema_version FROM macro_signal_log"
    ).fetchone()
    conn.close()
    assert score_count == 1
    assert macro_count == 1
    assert row[:4] == ("11/12/2026 10:00:00 BRT", 82, 78, 0)
    assert json.loads(row[4])[0]["name"] == "EUR/BRL"
    assert row[5:] == (0, 5751.2, 1, 1)
