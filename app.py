#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Charral — Central de Operações (novo sistema)
Página única: card de viés por confluências intermercado + parâmetros
diários do indicador (lógica do busca_parametros.py v4) + agenda Tier A
com alerta 15 minutos antes e gráfico de câmbio intradiário.

Score: -100 (vendido em dólar) .. +100 (comprado em dólar).
Pesos e limiares são hipótese inicial a calibrar com o log em SQLite.
"""
import json
import math
import os
import re
import sqlite3
import threading
import time
import warnings
import xml.etree.ElementTree as ET
from datetime import date, datetime, time as dtime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

import holidays
import base64
import hmac

import requests
import yfinance as yf
from dateutil.easter import easter
from brapi_client import BrapiClient

warnings.filterwarnings("ignore")

BRT = ZoneInfo("America/Sao_Paulo")
UTC = timezone.utc
MACRO_ALERT_ENABLED = os.environ.get("CHARRAL_MACRO_ALERT_ENABLED", "0").strip().lower() in {"1", "true", "yes", "on"}
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
try:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
except Exception:
    DATA_DIR = Path(".")
STATIC_DIR = Path(__file__).parent / "static"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
BRAPI = BrapiClient(api_key=os.environ.get("BRAPI_API_KEY", ""), data_dir=DATA_DIR)
PORT = int(os.environ.get("PORT", "8000"))

# ============================================================
# SINAIS DE CONFLUÊNCIA  (peso, direção: +1 alta=compra dólar)
# ============================================================
SIGNALS = [
    # grupo, nome, ticker, peso, direção, vol típica diária, tipo
    ("Câmbio global", "DXY", "DX-Y.NYB", 16, +1, 0.35, "pct"),
    ("Câmbio global", "USD/JPY", "JPY=X", 4, +1, 0.45, "pct"),
    ("Câmbio global", "EUR/USD", "EURUSD=X", 3, -1, 0.40, "pct"),
    ("Emergentes", "USD/MXN", "MXN=X", 12, +1, 0.55, "pct"),
    ("Emergentes relativos", "EUR/MXN", "EURMXN=X", 8, +1, 0.70, "pct"),
    ("Emergentes relativos", "EUR/BRL", "EURBRL=X", 8, +1, 0.65, "pct"),
    ("Emergentes", "USD/ZAR", "ZAR=X", 5, +1, 0.70, "pct"),
    ("Emergentes", "USD/CLP", "CLP=X", 4, +1, 0.65, "pct"),
    ("Emergentes", "USD/COP", "COP=X", 4, +1, 0.65, "pct"),
    ("Juros EUA", "Juros EUA 5 anos (ZF)", "ZF=F", 9, +1, 6.0, "futbp"),
    ("Juros EUA", "Juros EUA 10 anos (ZN)", "ZN=F", 6, +1, 6.0, "futbp"),
    ("Risco", "S&P Futuro", "ES=F", 4, -1, 0.85, "pct"),
    ("Risco", "Nasdaq Futuro", "NQ=F", 3, -1, 1.05, "pct"),
    ("Risco", "VIX", "^VIX", 5, +1, 6.0, "pct"),
    ("Risco", "Euro Stoxx", "^STOXX50E", 1.5, -1, 0.95, "pct"),
    ("Risco", "DAX", "^GDAXI", 1.5, -1, 0.95, "pct"),
    ("Risco", "Hang Seng", "^HSI", 1, -1, 1.10, "pct"),
    ("Risco", "EWZ (Brasil)", "EWZ", 1, -1, 1.60, "pct"),
    ("Commodities", "Brent", "BZ=F", 4, -1, 1.80, "pct"),
    ("Commodities", "Soja", "ZS=F", 2, -1, 1.00, "pct"),
    ("Commodities", "Vale (proxy minério)", "VALE", 2, -1, 1.90, "pct"),
]
EUROPE_TICKERS = {"^STOXX50E", "^GDAXI"}
ASIA_TICKERS = {"^HSI"}
# Futuros de Treasury: preco sobe = juro cai. Duracao aprox. p/ converter
# variacao de preco em bp de juro (ZF 5 anos, ZN 10 anos).
FUT_DURATION = {"ZF=F": 4.5, "ZN=F": 8.0}


def session_multiplier(ticker, now_brt):
    """Decaimento por sessão: Europa zera no fechamento, Ásia até 11h."""
    t = now_brt.time()
    if ticker in EUROPE_TICKERS:
        # fechamento europeu 12:30/13:30 BRT conforme horário de verão
        if t >= dtime(13, 30):
            return 0.0
        if t >= dtime(12, 30):
            return 0.4
        return 1.0
    if ticker in ASIA_TICKERS:
        if t >= dtime(11, 0):
            return 0.0
        if t >= dtime(9, 0):
            return 0.5
        return 1.0
    return 1.0


# ============================================================
# COLETA DE COTAÇÕES (Yahoo/yfinance, lote, cache em memória)
# ============================================================
def _series_stats(series):
    """Retorna preço, variação do dia, variação 60min e timestamp."""
    s = series.dropna()
    if len(s) < 2:
        return None
    last_ts = s.index[-1]
    last = float(s.iloc[-1])
    last_day = last_ts.date()
    prev = None
    for ts, val in zip(reversed(s.index), reversed(s.values)):
        if ts.date() < last_day:
            prev = float(val)
            break
    if prev is None:
        return None
    hour_ago = None
    target = last_ts - timedelta(minutes=60)
    for ts, val in zip(reversed(s.index), reversed(s.values)):
        if target - timedelta(minutes=5) <= ts <= target:
            hour_ago = float(val)
            break
        if ts < target:
            break
    return {
        "price": last,
        "prev": prev,
        "hour_ago": hour_ago,
        "ts": last_ts,
    }


def fetch_quotes():
    tickers = [s[2] for s in SIGNALS]
    out = {}
    try:
        data = yf.download(
            tickers, period="5d", interval="5m",
            group_by="ticker", threads=True, progress=False,
            auto_adjust=False, timeout=15,
        )
    except Exception as e:
        print(f"[quotes] erro download: {e}", flush=True)
        return out
    # Referencia = fechamento diario anterior (settlement), nao meia-noite NY.
    daily_prev = {}
    try:
        daily = yf.download(tickers, period="7d", interval="1d", group_by="ticker",
                            threads=True, progress=False, auto_adjust=False, timeout=15)
        for ticker in tickers:
            try:
                closes = daily["Close"] if len(tickers)==1 else daily[ticker]["Close"]
                vals=[float(v) for v in closes.dropna().values if float(v)!=0]
                if len(vals)>=2: daily_prev[ticker]=vals[-2]
            except Exception: pass
    except Exception as e:
        print(f"[quotes-daily] {e}", flush=True)
    for ticker in tickers:
        try:
            if len(tickers) == 1:
                closes = data["Close"]
            else:
                closes = data[ticker]["Close"]
            stats = _series_stats(closes)
            if stats:
                if ticker in daily_prev: stats["prev"]=daily_prev[ticker]
                out[ticker] = stats
        except Exception as e:
            print(f"[quotes] {ticker}: {e}", flush=True)
    return out


def read_market_reference(name):
    try:
        value = json.loads((DATA_DIR / f"market_{name}.json").read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def save_market_reference(name, value):
    target = DATA_DIR / f"market_{name}.json"
    temporary = target.with_suffix(".tmp")
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        temporary.replace(target)
    except (OSError, ValueError) as exc:
        print(f"[market cache] {name}: {exc}", flush=True)


def merge_market_quotes(saved, fetched):
    """Keep each newest observation; only the current fetch can activate it."""
    merged = {ticker: {**row, "displayOnly": True} for ticker, row in saved.items()}
    for ticker, row in fetched.items():
        stamp = row["ts"]
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=UTC)
        previous = merged.get(ticker)
        if (not previous or stamp >= previous["ts"]) and all(
            math.isfinite(row[key]) and row[key] != 0 for key in ("price", "prev")
        ):
            hour_ago = row.get("hour_ago")
            merged[ticker] = {**row, "ts": stamp, "hour_ago": (
                hour_ago if hour_ago and math.isfinite(hour_ago) else None
            )}
    return merged


def evaluate_macro_alert(rows, score, concordance, fresh_pct, pair, bcb_flag, now_brt):
    """Extreme macro confluence filter; not a statistical probability."""
    result = {
        "active": False, "direction": None, "label": "SEM FOR\u00c7A EXTREMA",
        "score": round(float(score or 0)),
        "pairScore": pair.get("score") if pair else None,
        "concordance": round(float(concordance or 0)),
        "freshPct": round(float(fresh_pct or 0)),
        "confirmations": [], "reasons": [],
        "blockedReason": "Conflu\u00eancia abaixo dos crit\u00e9rios extremos.",
    }
    if not MACRO_ALERT_ENABLED:
        result["blockedReason"] = "Radar em valida\u00e7\u00e3o hist\u00f3rica: alertas operacionais desativados."
        return result
    if bcb_flag:
        result["blockedReason"] = "Leitura suspensa: atua\u00e7\u00e3o do BCB registrada."
        return result
    if now_brt is None or not (dtime(8, 55) <= now_brt.time() <= dtime(17, 30)):
        result["blockedReason"] = "Fora da janela operacional de alertas (08:55\u201317:30 BRT)."
        return result
    if not pair or pair.get("score") is None:
        result["blockedReason"] = "Sem leitura relativa EUR/USD e moedas emergentes."
        return result

    by_name = {row.get("name"): row for row in rows}

    def fresh(row):
        if not isinstance(row, dict):
            return False
        age = row.get("ageMin")
        return bool(row.get("active") and not row.get("stale")
                    and isinstance(age, (int, float)) and 0 <= age <= 15
                    and row.get("contribution") is not None)

    global_rows = [by_name.get("DXY"), by_name.get("EUR/USD")]
    global_fresh = [row for row in global_rows if fresh(row)]
    emerging_names = ("USD/MXN", "EUR/MXN", "EUR/BRL")
    emerging_rows = [by_name.get(name) for name in emerging_names]
    pair_score = float(pair.get("score") or 0)

    for direction, label in ((1, "COMPRA FORTE"), (-1, "VENDA FORTE")):
        aligned = [row for row in emerging_rows
                   if fresh(row) and float(row.get("contribution") or 0) * direction > 0.15]
        brazil = by_name.get("EUR/BRL")
        gates = (
            float(score or 0) * direction >= 70
            and pair_score * direction >= 65
            and float(concordance or 0) >= 75
            and float(fresh_pct or 0) >= 90
            and bool(global_fresh)
            and len(aligned) >= 2
            and fresh(brazil)
            and float(brazil.get("contribution") or 0) * direction > 0.15
        )
        if gates:
            names = [row["name"] for row in aligned]
            result.update({
                "active": True, "direction": "buy" if direction > 0 else "sell",
                "label": label, "confirmations": names,
                "reasons": [f"{row['name']} {float(row['change']):+.2f}%"
                            for row in aligned if row.get("change") is not None],
                "blockedReason": None,
            })
            return result
    return result


def compute_bias(quotes, now_brt, bcb_flag):
    rows = []
    total_weight = 0.0
    weighted = 0.0
    fresh_weight = 0.0
    expected_weight = 0.0
    group_scores = {}
    now_utc = now_brt.astimezone(UTC)
    for group, name, ticker, weight, direction, vol, kind in SIGNALS:
        q = quotes.get(ticker)
        session_weight = weight * session_multiplier(ticker, now_brt)
        expected_weight += session_weight
        row = {
            "group": group, "name": name, "ticker": ticker,
            "weight": weight, "direction": direction, "kind": kind,
            "price": None, "change": None, "change60": None,
            "contribution": 0.0, "ageMin": None, "stale": True,
            "active": False,
        }
        if q:
            if kind == "futbp":
                dur = FUT_DURATION.get(ticker, 6.0)
                change = -(q["price"] / q["prev"] - 1) * 10000 / dur if q["prev"] else 0.0
                change60 = (
                    -(q["price"] / q["hour_ago"] - 1) * 10000 / dur
                    if q["hour_ago"] else 0.0
                )
            elif kind == "bp":
                change = (q["price"] - q["prev"]) * 100.0
                change60 = (
                    (q["price"] - q["hour_ago"]) * 100.0
                    if q["hour_ago"] is not None else 0.0
                )
            else:
                change = (q["price"] / q["prev"] - 1) * 100 if q["prev"] else 0.0
                change60 = (
                    (q["price"] / q["hour_ago"] - 1) * 100
                    if q["hour_ago"] else 0.0
                )
            ts = q["ts"]
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
            age = (now_utc - ts.astimezone(UTC)).total_seconds() / 60
            fresh = 0 <= age <= 30 and not q.get("displayOnly")
            combined = 0.6 * change + 0.4 * change60 if q["hour_ago"] else change
            z = combined / vol if vol else 0.0
            s = math.tanh(z / 1.2)
            eff_weight = session_weight if fresh else 0.0
            contribution = eff_weight * direction * s
            row.update({
                "price": round(q["price"], 4),
                "change": round(change, 2),
                "change60": round(change60, 2),
                "contribution": round(contribution, 2),
                "ageMin": round(age),
                "observedAt": ts.isoformat(),
                "source": "Yahoo Finance · velas de 5 min",
                "stale": not fresh,
                "active": eff_weight > 0,
                "effWeight": eff_weight,
            })
            if eff_weight > 0:
                total_weight += eff_weight
                weighted += contribution
                if age <= 15:
                    fresh_weight += eff_weight
                g = group_scores.setdefault(group, [0.0, 0.0])
                g[0] += contribution
                g[1] += eff_weight
        rows.append(row)

    score = round(weighted / expected_weight * 100) if expected_weight else 0
    score = max(-100, min(100, score))
    direction = (score > 0) - (score < 0)
    # concordância: peso alinhado com o sinal do score
    aligned = sum(
        r["effWeight"] for r in rows
        if r["active"] and r["contribution"] * direction > 0.05
    )
    concordance = round(aligned / total_weight * 100) if total_weight else 0
    fresh_pct = round(fresh_weight / expected_weight * 100) if expected_weight else 0

    # Limiares conservadores: o score mede força direcional, não probabilidade.
    # A confiança/cobertura abaixo impedem que poucos sinais produzam uma decisão.
    score_confidence = round(min(100, max(0, 0.7 * concordance + 0.3 * fresh_pct)))
    independent_groups = len([g for g in group_scores.values() if g[1] > 0])
    decision_ready = score_confidence >= 70 and fresh_pct >= 75 and independent_groups >= 3
    if score >= 60 and decision_ready:
        label, level = "VIÉS COMPRADO FORTE", 2
    elif score >= 35:
        label, level = "VIÉS COMPRADO FRACO", 1
    elif score <= -60 and decision_ready:
        label, level = "VIÉS VENDIDO FORTE", -2
    elif score <= -35:
        label, level = "VIÉS VENDIDO FRACO", -1
    else:
        label, level = "NEUTRO / MISTO", 0

    mixed = False
    if level != 0 and concordance < 60:
        mixed = True
        level = 1 if level == 2 else (-1 if level == -2 else 0)
        label = {
            1: "VIÉS COMPRADO FRACO — MISTO",
            -1: "VIÉS VENDIDO FRACO — MISTO",
            0: "NEUTRO / MISTO",
        }[level]

    active_rows = [r for r in rows if r["active"]]
    favor = sorted(
        [r for r in active_rows if r["contribution"] * direction > 0.3],
        key=lambda r: -abs(r["contribution"]),
    )[:3]
    against = sorted(
        [r for r in active_rows if r["contribution"] * direction < -0.3],
        key=lambda r: -abs(r["contribution"]),
    )[:2]

    def reason(r):
        if r["kind"] in ("bp", "futbp"):
            return f"{r['name']} {r['change']:+.0f} bp"
        return f"{r['name']} {r['change']:+.2f}%"

    groups = [
        {"name": g, "score": round(v[0] / v[1] * 100) if v[1] else 0}
        for g, v in group_scores.items()
    ]

    # Par original Rosano: Europa-bolsas (Euro Stoxx/DAX) x USD/MXN.
    # Europa positiva + USD/MXN negativo = vender dolar; inverso = comprar.
    # EUR/USD e contexto (57,6% do DXY, redundante), nao substitui Europa.
    by_name = {r["name"]: r for r in rows}
    euro_row, mxn_row = by_name.get("EUR/USD"), by_name.get("USD/MXN")
    eur_mxn_row, eur_brl_row = by_name.get("EUR/MXN"), by_name.get("EUR/BRL")
    europe_rows=[by_name.get(n) for n in ("Euro Stoxx","DAX")]
    europe_active=[r for r in europe_rows if r and r["active"] and r["change"] is not None]
    europe_change=round(sum(r["change"] for r in europe_active)/len(europe_active),2) if europe_active else None
    mxn_change=mxn_row["change"] if mxn_row and mxn_row["active"] and mxn_row["change"] is not None else None
    eur_change=euro_row["change"] if euro_row and euro_row["active"] and euro_row["change"] is not None else None
    eur_mxn_change=eur_mxn_row["change"] if eur_mxn_row and eur_mxn_row["active"] and eur_mxn_row["change"] is not None else None
    eur_brl_change=eur_brl_row["change"] if eur_brl_row and eur_brl_row["active"] and eur_brl_row["change"] is not None else None
    if europe_change is not None and mxn_change is not None:
        sell_pressure=((europe_change/0.95)+(-mxn_change/0.55))/2
        pair_score=round(-math.tanh(sell_pressure/1.2)*100)
        if pair_score>=55: state,pair_label="compradora","CONFLU\u00caNCIA COMPRADORA FORTE"
        elif pair_score>=25: state,pair_label="compradora","CONFLU\u00caNCIA COMPRADORA"
        elif pair_score<=-55: state,pair_label="vendedora","CONFLU\u00caNCIA VENDEDORA FORTE"
        elif pair_score<=-25: state,pair_label="vendedora","CONFLU\u00caNCIA VENDEDORA"
        else: state,pair_label="neutra","PAR SEM CONFLU\u00caNCIA FORTE"
        if pair_score<=-25: explain="Europa-bolsas e USD/MXN favorecem venda de d\u00f3lar (Europa firme e/ou peso forte). EUR/USD \u00e9 s\u00f3 contexto."
        elif pair_score>=25: explain="Europa-bolsas e USD/MXN favorecem compra de d\u00f3lar (Europa fraca e/ou peso fraco). EUR/USD \u00e9 s\u00f3 contexto."
        else: explain="Europa-bolsas \u00d7 USD/MXN sem conflu\u00eancia forte; n\u00e3o decidir s\u00f3 pelo par."
        pair={"europeChange":europe_change,"mxnChange":mxn_change,"eurUsdChange":eur_change,
              "eurMxnChange":eur_mxn_change,"eurBrlChange":eur_brl_change,
              "score":pair_score,"state":state,"label":pair_label,"explain":explain,
              "europeActive":bool(europe_active),"activeSignals":len(europe_active)+1,
              "concept":"Europa-bolsas (Euro Stoxx/DAX) x USD/MXN"}
    else:
        pair={"europeChange":europe_change,"mxnChange":mxn_change,"eurUsdChange":eur_change,
              "eurMxnChange":eur_mxn_change,"eurBrlChange":eur_brl_change,
              "score":None,"state":"aguardando","label":"AGUARDANDO EUROPA \u00d7 USD/MXN",
              "explain":"Aguardando Europa-bolsas (Euro Stoxx/DAX) e USD/MXN frescos. EUR/USD n\u00e3o substitui Europa.",
              "europeActive":bool(europe_active),"activeSignals":len(europe_active)+(1 if mxn_change is not None else 0),
              "concept":"Europa-bolsas (Euro Stoxx/DAX) x USD/MXN"}
    macro_alert = evaluate_macro_alert(
        rows, score, concordance, fresh_pct, pair, bcb_flag, now_brt
    )
    return {
        "score": score,
        "label": label,
        "level": level,
        "mixed": mixed,
        "concordance": concordance,
        "confidence": score_confidence,
        "coverage": fresh_pct, "coverageDetail": {"freshWeight": round(fresh_weight,1), "expectedWeight": round(expected_weight,1), "activeWeight": round(total_weight,1), "activeSignals": len(active_rows), "totalSignals": len(rows)},
        "independentGroups": independent_groups,
        "decisionReady": decision_ready,
        "scorePolicy": {
            "buy": 60, "sell": -60, "watchBuy": 35, "watchSell": -35,
            "minConfidence": 70, "minCoverage": 75, "minGroups": 3,
            "note": "Força direcional calibrada; não representa probabilidade.",
        },
        "freshPct": fresh_pct,
        "favor": [reason(r) for r in favor],
        "against": [reason(r) for r in against],
        "groups": groups,
        "pairEuropeMxn": pair,
        "macroAlert": macro_alert,
        "signals": rows,
        "bcbFlag": bcb_flag,
    }


# ============================================================
# PARÂMETROS DIÁRIOS (lógica do busca_parametros.py v4)
# ============================================================
SEM_PREGAO_B3_FIXOS = {(12, 24), (12, 31)}
_CAL_CACHE = {}


def _dias_fechados_b3(ano):
    if ano not in _CAL_CACHE:
        fechados = set(holidays.Brazil(years=ano).keys())
        pascoa = easter(ano)
        fechados |= {
            pascoa - timedelta(days=48),
            pascoa - timedelta(days=47),
            pascoa - timedelta(days=2),
            pascoa + timedelta(days=60),
            date(ano, 1, 25),
        }
        fechados |= {date(ano, m, d) for (m, d) in SEM_PREGAO_B3_FIXOS}
        _CAL_CACHE[ano] = fechados
    return _CAL_CACHE[ano]


def dia_util_b3(d):
    return d.weekday() < 5 and d not in _dias_fechados_b3(d.year)


def ultimo_dia_util(data=None):
    d = (data or datetime.now(BRT).date()) - timedelta(days=1)
    while not dia_util_b3(d):
        d -= timedelta(days=1)
    return d


def proximo_dia_util(data=None):
    d = data or datetime.now(BRT).date()
    while not dia_util_b3(d):
        d += timedelta(days=1)
    return d


def calcular_dias_di(data_operacao, vencimento_dol=None):
    """Pregões B3 entre o próximo dia operacional e o vencimento DOL (inclusive)."""
    if not vencimento_dol:
        return None
    try:
        vencimento = (
            date.fromisoformat(vencimento_dol)
            if isinstance(vencimento_dol, str) else vencimento_dol
        )
    except (TypeError, ValueError):
        return None
    if vencimento <= data_operacao or not dia_util_b3(vencimento):
        return None
    return sum(
        1 for offset in range(1, (vencimento - data_operacao).days + 1)
        if dia_util_b3(data_operacao + timedelta(days=offset))
    )


def _valid_day(ano, mes, dia):
    try:
        date(ano, mes, dia)
        return True
    except ValueError:
        return False


def _buscar_ptax_quote(data):
    """Official BCB PTAX sell quote for the date; preserve source precision."""
    data_str = data.strftime("%m-%d-%Y")
    url = (
        "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
        f"CotacaoDolarDia(dataCotacao=@dataCotacao)?@dataCotacao='{data_str}'&$format=json"
    )
    try:
        r = requests.get(url, timeout=15, headers=HEADERS)
        r.raise_for_status()
        dados = r.json().get("value", [])
        if not dados:
            return None
        row = dados[-1]
        return {
            "compra": float(row["cotacaoCompra"]),
            "venda": float(row["cotacaoVenda"]),
            "pontos": float(row["cotacaoVenda"]) * 1000,
            "dataHora": row.get("dataHoraCotacao"),
        }
    except Exception as e:
        print(f"[ptax] BCB indisponível: {e}", flush=True)
        return None


def buscar_ptax(data):
    quote = _buscar_ptax_quote(data)
    return quote["pontos"] if quote else None


def _biquote_bars(symbol, interval, start_utc=None, end_utc=None, limit=20):
    """Biquote OHLC bars; UTC open timestamps and explicit closed-bar flag."""
    params = {"interval": interval, "limit": limit}
    if start_utc is not None:
        params["from"] = start_utc.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if end_utc is not None:
        params["to"] = end_utc.astimezone(UTC).isoformat().replace("+00:00", "Z")
    r = requests.get(
        f"https://biquote.io/api/{symbol}/ohlc", params=params,
        timeout=15, headers=HEADERS,
    )
    r.raise_for_status()
    payload = r.json()
    if payload.get("symbol") != symbol or not isinstance(payload.get("bars"), list):
        raise ValueError(f"resposta OHLC inválida para {symbol}")
    return payload["bars"]


def _biquote_candle(symbol, day, start_time, interval_minutes=5):
    start_local = datetime.combine(day, start_time, BRT)
    end_local = start_local + timedelta(minutes=interval_minutes)
    start_utc = start_local.astimezone(UTC)
    end_utc = end_local.astimezone(UTC)
    bars = _biquote_bars(symbol, f"{interval_minutes}m", start_utc, end_utc, limit=5)
    expected = start_utc
    for bar in bars:
        try:
            opened = datetime.fromisoformat(bar["openTime"].replace("Z", "+00:00"))
            if opened == expected and not bar.get("isOpen", True) and float(bar.get("tickVolume", 0)) > 0:
                close = float(bar["close"])
                if close > 0:
                    return bar, start_local, end_local
        except (KeyError, TypeError, ValueError):
            continue
    return None, start_local, end_local




def buscar_comercial_fechamento(dia_referencia):
    """USD/BRL spot M5 16:55–17:00 BRT; validate the exact Yahoo candle."""
    try:
        bar, inicio, fim = _biquote_candle("USDBRL", dia_referencia, dtime(16, 55), 5)
        if not bar:
            print(f"[spot] Biquote missing closed USDBRL 16:55-17:00 candle for {dia_referencia}", flush=True)
            return None, None
        close = float(bar["close"])
        yahoo = _yahoo_chart(
            "BRL=X", inicio, fim + timedelta(minutes=5), "5m"
        )
        yahoo_close = next(
            (float(value) for ts, value in yahoo if ts == inicio), None
        )
        if yahoo_close is None or yahoo_close <= 0:
            print("[spot] Yahoo BRL=X exact 16:55 candle unavailable; not freezing USDComercial", flush=True)
            return None, None
        diferenca_pontos = abs(close - yahoo_close) * 1000.0
        if diferenca_pontos > 5.0:
            print(
                f"[spot] source divergence at exact 16:55 candle: "
                f"Biquote={close:.5f}, Yahoo={yahoo_close:.5f}, "
                f"diff={diferenca_pontos:.2f} pts; value not frozen",
                flush=True,
            )
            return None, None
        fonte = (
            f"Biquote USDBRL (Broker 1) M5 {inicio:%H:%M}-{fim:%H:%M} BRT "
            f"close={close:.5f}; Yahoo BRL=X same candle={yahoo_close:.5f} "
            f"(diff={diferenca_pontos:.2f} pts); ticks={int(bar.get('tickVolume', 0))}"
        )
        return close * 1000.0, fonte
    except Exception as e:
        print(f"[spot] Biquote/Yahoo validation unavailable: {e}", flush=True)
    return None, None


def buscar_taxa_di():
    """Use exact SGS 12 daily CDI and validate against official SGS 4389."""
    try:
        urls = {
            "daily": "https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados/ultimos/10?formato=json",
            "annual": "https://api.bcb.gov.br/dados/serie/bcdata.sgs.4389/dados/ultimos/10?formato=json",
        }
        series = {}
        for name, url in urls.items():
            response = requests.get(url, timeout=15, headers=HEADERS)
            response.raise_for_status()
            rows = response.json()
            series[name] = {
                datetime.strptime(row["data"], "%d/%m/%Y").date(): float(row["valor"])
                for row in rows if row.get("data") and row.get("valor") is not None
            }
        common = set(series["daily"]) & set(series["annual"])
        if not common:
            raise ValueError("SGS 12 and SGS 4389 have no common observation date")
        reference = max(common)
        daily_percent = series["daily"][reference]
        daily_rate = daily_percent / 100.0
        annual_rate = ((1.0 + daily_rate) ** 252 - 1.0) * 100.0
        published_rate = series["annual"][reference]
        if abs(annual_rate - published_rate) > 0.01:
            raise ValueError(f"SGS 12/4389 mismatch: calculated={annual_rate:.12f}, published={published_rate:.2f}")
        source = (f"BCB SGS 12 {reference:%d/%m/%Y} daily={daily_percent:.6f}% "
                  f"annualized_unrounded={annual_rate:.12f}% ; SGS 4389 check={published_rate:.2f}%")
        return annual_rate, source
    except Exception as e:
        print(f"[taxa-di] BCB SGS unavailable or failed validation: {e}", flush=True)
        return None, None


_LETRAS_VENCIMENTO = "FGHJKMNQUVXZ"  # jan..dez (padrão B3)


_WDO_DAILY_CACHE = {"loadedAt": 0.0, "attemptedAt": 0.0, "requestedDay": None, "session": None, "candles": []}
_BINANCE_BRZ_CACHE = {"loadedAt": 0.0, "candles": []}
_INVESTING_CACHE = {}


def fetch_investing_daily(root, reference_day=None):
    """Daily OHLC from Investing's public historical page through its text proxy.

    The proxy is used because Investing blocks direct server requests with a
    challenge. We parse only the public table and require complete OHLC rows.
    """
    urls = {
        "WDO": "https://r.jina.ai/http://br.investing.com/currencies/usd-brl-mini-futures-historical-data",
        "DOL": "https://r.jina.ai/https://br.investing.com/currencies/usd-brl-bmf-futures-historical-data",
    }
    key = f"{root}:{reference_day or ''}"
    cached = _INVESTING_CACHE.get(key)
    if cached and time.time() - cached["loadedAt"] < 900:
        return list(cached["candles"])
    response = requests.get(urls[root], timeout=30, headers={"User-Agent": "CHARRAL/2.0"})
    response.raise_for_status()
    rows = []
    for line in response.text.splitlines():
        fields = [field.strip() for field in line.strip().strip("|").split("|")]
        if len(fields) < 7 or not re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", fields[0]):
            continue
        try:
            day = datetime.strptime(fields[0], "%d.%m.%Y").date()
            values = fields[1:6]
        except ValueError:
            continue
        if reference_day and day > reference_day:
            continue
        parse_price = lambda value: float(value.replace('.', '').replace(',', '.'))
        try:
            # Investing displays B3 prices as points (e.g. 5.775,50), already
            # matching the application's point convention.
            close, opened, high, low = [parse_price(value) for value in values[:4]]
            volume_text = values[4].replace(',', '.').upper()
            multiplier = 1_000_000 if volume_text.endswith('M') else 1_000 if volume_text.endswith('K') else 1
            volume = int(float(re.sub(r'[^0-9.]', '', volume_text) or 0) * multiplier)
            if not 3000 < low <= min(opened, close) <= max(opened, close) <= high < 9000:
                continue
            rows.append({"time": int(datetime.combine(day, dtime(12), BRT).timestamp()),
                         "date": day.isoformat(), "open": opened, "high": high,
                         "low": low, "close": close, "volume": volume,
                         "source": f"Investing.com {root} · OHLC diário via página pública",
                         "symbol": _simbolo_wdo_vigente(day) if root == "WDO" else _simbolo_dol_vigente(day)})
        except (ValueError, TypeError):
            continue
    rows.sort(key=lambda item: item["date"])
    if not rows:
        raise ValueError(f"Investing {root} não retornou tabela OHLC completa")
    _INVESTING_CACHE[key] = {"loadedAt": time.time(), "candles": rows}
    return rows


def fetch_brapi_wdo_daily(reference_day):
    symbol = _simbolo_wdo_vigente(reference_day)
    payload = None
    if BRAPI._get_api_key():
        payload = BRAPI._get("futures/historical", {
            "symbol": symbol,
            "startDate": (reference_day - timedelta(days=45)).isoformat(),
            "endDate": reference_day.isoformat(),
            "sortOrder": "asc",
        }, ttl_seconds=3600)
    if not payload:
        response = requests.get(
            "https://brapi.dev/api/v2/futures/historical",
            params={
                "symbol": symbol,
                "startDate": (reference_day - timedelta(days=45)).isoformat(),
                "endDate": reference_day.isoformat(),
                "sortOrder": "asc",
            }, timeout=15, headers=HEADERS,
        )
        response.raise_for_status()
        payload = response.json()
    history = ((payload or {}).get("future") or {}).get("history") or []
    candles = []
    for record in history:
        try:
            day = datetime.fromtimestamp(int(record["date"]), UTC).date()
            high, low = float(record["high"]), float(record["low"])
            close = float(record["close"])
            # Um candle exige abertura real; não inventar abertura com o fechamento.
            if record.get("open") is None:
                continue
            opened = float(record["open"])
            if (not 3000 < low <= min(opened, close) <= max(opened, close) <= high < 9000):
                continue
            candles.append({
                "time": int(datetime.combine(day, dtime(12), BRT).timestamp()),
                "date": day.isoformat(), "open": opened, "high": high,
                "low": low, "close": close,
                "volume": int(record.get("volume") or 0),
                "trades": int(record.get("trades") or 0),
                "source": "brapi WDO",
                "symbol": symbol,
            })
        except (TypeError, ValueError, KeyError, OverflowError):
            continue
    return candles


def fetch_binance_usdbrl():
    response = requests.get(
        "https://fapi.binance.com/fapi/v1/klines",
        params={"symbol": "USDBRLUSDT", "interval": "1d", "limit": 100},
        timeout=12, headers=HEADERS,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        raise ValueError("resposta de candles Binance inválida")
    candles = []
    for row in payload:
        try:
            epoch = int(row[0]) // 1000
            opened, high, low, close = (float(value) for value in row[1:5])
            if (not 3 < low <= min(opened, close) <= max(opened, close) <= high < 9):
                continue
            candles.append({
                "time": epoch, "open": opened, "high": high, "low": low,
                "close": close, "source": "Binance USDBRLUSDT · perpétuo",
                "symbol": "USDBRLUSDT",
            })
        except (TypeError, ValueError, IndexError, OverflowError):
            continue
    if not candles:
        raise ValueError("Binance não retornou velas USD/BRL válidas")
    return candles


def fetch_wdo_chart():
    now = datetime.now(BRT)
    closed_day = now.date()
    if not dia_util_b3(closed_day) or now.time() < dtime(20):
        closed_day = ultimo_dia_util(closed_day)
    cache = dict(_WDO_DAILY_CACHE)
    if not cache["candles"]:
        saved = read_market_reference("wdo").get("candles") or []
        if saved:
            cache.update(candles=saved, session=saved[-1]["date"])
            _WDO_DAILY_CACHE.update(cache)
    retry_after = 1800 if now.time() >= dtime(20) else 4 * 3600
    due = (cache["requestedDay"] != closed_day.isoformat()
           or time.time() - cache["attemptedAt"] >= retry_after)
    if due:
        cache.update(attemptedAt=time.time(), requestedDay=closed_day.isoformat())
        _WDO_DAILY_CACHE.update(attemptedAt=cache["attemptedAt"], requestedDay=cache["requestedDay"])
        try:
            candles = fetch_investing_daily("WDO", closed_day)
            if not candles or candles[-1]["date"] < closed_day.isoformat():
                fallback = fetch_brapi_wdo_daily(closed_day)
                if fallback and (not candles or fallback[-1]["date"] > candles[-1]["date"]):
                    candles = fallback
            # Exibe todo o histórico disponível, mas não o rotula como atual
            # quando a publicação EOD da Brapi ainda está atrasada.
            if candles and (not cache["session"] or candles[-1]["date"] >= cache["session"]):
                if candles != cache["candles"]:
                    save_market_reference("wdo", {"candles": candles})
                cache.update(loadedAt=time.time(), session=candles[-1].get("date"), candles=candles)
                _WDO_DAILY_CACHE.update(cache)
        except Exception as exc:
            print(f"[chart] Investing/brapi WDO: {type(exc).__name__}", flush=True)
    wdo = cache.get("candles") or []
    if not wdo and _WDO_DAILY_CACHE.get("candles"):
        wdo = _WDO_DAILY_CACHE["candles"]
    try:
        if time.time() - _BINANCE_BRZ_CACHE["loadedAt"] >= 900:
            _BINANCE_BRZ_CACHE.update(loadedAt=time.time(), candles=fetch_binance_usdbrl())
    except Exception as exc:
        print(f"[chart] Binance USD/BRL: {type(exc).__name__}", flush=True)
    reference = _BINANCE_BRZ_CACHE.get("candles") or []
    session = cache.get("session")
    status = "closed" if session == closed_day.isoformat() and wdo else "delayed" if wdo else "empty"
    return {
        "session": session, "expectedSession": closed_day.isoformat(),
        "marketOpen": wdo_session(now)[1], "status": status,
        "source": wdo[-1].get("source", "WDO · fim do dia") if wdo else None,
        "lastCandleAt": wdo[-1]["time"] if wdo else None,
        "symbol": wdo[-1]["symbol"] if wdo else _simbolo_wdo_vigente(closed_day),
        "candles": wdo,
        "reference": {
            "source": "Binance USDBRLUSDT · perpétuo com margem em USDT",
            "symbol": "USDBRLUSDT", "candles": reference,
        } if reference else None,
    }


def _simbolo_wdo_vigente(dia_referencia):
    """Contrato WDO mais negociado: vencimento do mês seguinte."""
    ano, mes = dia_referencia.year, dia_referencia.month + 1
    if mes > 12:
        ano, mes = ano + 1, 1
    return f"WDO{_LETRAS_VENCIMENTO[mes - 1]}{ano % 100:02d}"


def _simbolo_dol_vigente(dia_referencia):
    """Contrato DOL (cheio) mais negociado: vencimento do mês seguinte."""
    ano, mes = dia_referencia.year, dia_referencia.month + 1
    if mes > 12:
        ano, mes = ano + 1, 1
    return f"DOL{_LETRAS_VENCIMENTO[mes - 1]}{ano % 100:02d}"


def _wdo_close_brapi(dia_referencia):
    """Fechamento (último negócio) do mini WDO na brapi, só p/ conferência cruzada."""
    simbolo = _simbolo_wdo_vigente(dia_referencia)
    payload = None
    if BRAPI._get_api_key():
        payload = BRAPI._get("futures/historical", {
            "symbol": simbolo,
            "startDate": dia_referencia.isoformat(),
            "endDate": dia_referencia.isoformat(),
            "sortOrder": "asc",
        }, ttl_seconds=3600)
    if not payload:
        r = requests.get(
            "https://brapi.dev/api/v2/futures/historical",
            params={"symbol": simbolo,
                    "startDate": dia_referencia.isoformat(),
                    "endDate": dia_referencia.isoformat()},
            timeout=15, headers=HEADERS,
        )
        r.raise_for_status()
        payload = r.json()
    for record in ((payload or {}).get("future") or {}).get("history") or []:
        try:
            day = datetime.fromtimestamp(int(record["date"]), UTC).date()
            if day == dia_referencia and record.get("close") is not None:
                return float(record["close"])
        except (TypeError, ValueError, KeyError, OverflowError):
            continue
    return None


def buscar_dolar_futuro(dia_referencia):
    """Fechamento EOD (último negócio) do DOL cheio, nunca settlement ou WDO.

    Fonte primária: brapi Pro (close = último negócio, settlement separado).
    O EOD da brapi pode ainda não ter saído às 20h; nesse caso o Investing
    entra só como PROVISÓRIO e com trava cruzada: o close diário da página
    pública do Investing já divergiu do último negócio (14/12/2026: 5791
    contra 5787,0 do DOL e 5787,5 do WDO). Se divergir >2 pts do fechamento
    do mini WDO na brapi, é rejeitado e o valor fica pendente para o retry
    de 5 min buscar a brapi de novo — nunca congela valor errado.
    """
    dados_brapi = BRAPI.get_dol_close(dia_referencia)
    if dados_brapi:
        contrato = {
            "symbol": dados_brapi["symbol"],
            "expirationDate": dados_brapi["expirationDate"],
            "lastTradeDate": dados_brapi["lastTradeDate"],
        }
        print(f"[dol] {dados_brapi['close']:.1f} ({dados_brapi['source']})", flush=True)
        return dados_brapi["close"], dados_brapi["source"], contrato

    try:
        investing = fetch_investing_daily("DOL", dia_referencia)
        row = next((item for item in investing if item["date"] == dia_referencia.isoformat()), None)
        if row:
            wdo_close = None
            try:
                wdo_close = _wdo_close_brapi(dia_referencia)
            except Exception as exc:
                print(f"[dol] conferência WDO indisponível: {type(exc).__name__}", flush=True)
            if wdo_close is not None and abs(row["close"] - wdo_close) > 2.0:
                print(f"[dol] Investing {row['close']:.1f} rejeitado: diverge "
                      f"{abs(row['close'] - wdo_close):.1f} pts do fechamento "
                      f"WDO {wdo_close:.1f} (brapi); aguardando brapi Pro DOL",
                      flush=True)
                row = None
        if row:
            fonte = (row["source"] + f" · {dia_referencia:%d/%m/%Y}"
                     " · provisório, revalidando na brapi")
            vencimento = date(dia_referencia.year + (1 if dia_referencia.month == 12 else 0),
                              1 if dia_referencia.month == 12 else dia_referencia.month + 1, 1)
            while not dia_util_b3(vencimento):
                vencimento += timedelta(days=1)
            contrato = {"symbol": row["symbol"], "expirationDate": vencimento.isoformat(),
                        "lastTradeDate": dia_referencia.isoformat()}
            print(f"[dol] {row['close']:.1f} ({fonte})", flush=True)
            return row["close"], fonte, contrato
    except Exception as exc:
        print(f"[dol] Investing indisponível: {type(exc).__name__}", flush=True)

    # Fallback estrito: Mesa só quando identifica DOL cheio e último negócio
    # no pregão de referência. A Mesa não informa vencimento confiável;
    # portanto não autoriza calcular DiasDI automaticamente.
    simbolo_dol = _simbolo_dol_vigente(dia_referencia)
    try:
        r = requests.get(
            "https://mesadodolar.com.br/api/v1/futuro",
            timeout=15, headers=HEADERS,
        )
        r.raise_for_status()
        for venc in r.json()["dados"].get("vencimentos") or []:
            if venc.get("simbolo") != simbolo_dol or not venc.get("ultimo"):
                continue
            quando = datetime.fromisoformat(
                venc["ultimo_negocio_em"].replace("Z", "+00:00")
            ).astimezone(BRT)
            if quando.date() == dia_referencia and quando.hour >= 17:
                valor = round(float(venc["ultimo"]) * 1000, 1)
                if not 3000 < valor < 9000 or abs(valor * 2 - round(valor * 2)) > 1e-6:
                    continue
                fonte = (f"Mesa do Dólar {simbolo_dol} · último negócio "
                         f"{dia_referencia:%d/%m/%Y} às {quando:%H:%M} BRT; "
                         "vencimento não confirmado pela brapi")
                print(f"[dol] {valor:.1f} ({fonte})", flush=True)
                return valor, fonte, None
            print(f"[dol] Mesa {simbolo_dol} último negócio {quando} "
                  f"não confirma fechamento de {dia_referencia}", flush=True)
    except Exception as e:
        print(f"[dol] erro Mesa: {type(e).__name__}", flush=True)

    print(
        f"[dol] DOL cheio {simbolo_dol} de {dia_referencia} indisponível; "
        "WDO mini, settlement e cotações sem timestamp não substituem close",
        flush=True,
    )
    return None, None, None


def buscar_extremos_mini(dia_referencia):
    """Extremos do pregão anterior = máxima/mínima do MINI (WDO).

    Correção 08/12/2026 (Alexandre Charral): o extremo é do mini
    dólar, não do dólar cheio — tem dia em que máxima/mínima dos
    dois diferem (08/12: WDO 5823,5/5724,0 × DOL 5823,0/5725,5).
    Antes vinha do DOL via Mesa do Dólar sem parâmetro de contrato.

    Fonte primária: Mesa do Dólar com `contrato=WDO` (consulta
    pública B3, atraso 15 min; às 20h o pregão já fechou). Só
    aceita o vencimento vigente com último negócio no dia de
    referência após 17h BRT — senão é extremo parcial/de outro dia.
    Fallback: brapi, high/low do WDO vigente na data exata (útil
    para corrigir base já congelada de dia passado, quando a Mesa
    já mostra o pregão corrente).
    """
    simbolo = _simbolo_wdo_vigente(dia_referencia)
    try:
        r = requests.get(
            "https://mesadodolar.com.br/api/v1/futuro",
            params={"contrato": "WDO"},
            timeout=15, headers=HEADERS,
        )
        r.raise_for_status()
        for venc in r.json()["dados"].get("vencimentos") or []:
            if venc.get("simbolo") != simbolo:
                continue
            if not venc.get("maximo") or not venc.get("minimo"):
                continue
            if not venc.get("ultimo_negocio_em"):
                continue
            quando = datetime.fromisoformat(
                venc["ultimo_negocio_em"].replace("Z", "+00:00")
            ).astimezone(BRT)
            maxima = round(float(venc["maximo"]) * 1000, 1)
            minima = round(float(venc["minimo"]) * 1000, 1)
            if (quando.date() == dia_referencia and quando.hour >= 17
                    and 3000 < minima < maxima < 9000):
                extremos = {
                    "maximaAnterior": maxima,
                    "minimaAnterior": minima,
                    "referencia": dia_referencia.strftime("%d/%m/%Y"),
                    "contrato": "WDO (mini)",
                    "simbolo": simbolo,
                    "fonte": (f"Mesa do Dólar {simbolo} · máxima/mínima "
                              f"do mini {dia_referencia:%d/%m}"),
                }
                print(f"[extremos] mini {maxima}/{minima} "
                      f"({extremos['fonte']})", flush=True)
                return extremos
            print(f"[extremos] Mesa {simbolo} último negócio {quando} "
                  f"não fecha {dia_referencia}", flush=True)
    except Exception as e:
        print(f"[extremos] erro Mesa WDO: {e}", flush=True)
    try:
        r = requests.get(
            "https://brapi.dev/api/v2/futures/historical",
            params={
                "symbol": simbolo,
                "startDate": (dia_referencia - timedelta(days=10)).isoformat(),
                "endDate": dia_referencia.isoformat(),
            },
            timeout=20, headers=HEADERS,
        )
        r.raise_for_status()
        historico = ((r.json().get("future") or {}).get("history")) or []
        for item in historico:
            item_data = datetime.fromtimestamp(item["date"], UTC).date()
            if item_data != dia_referencia:
                continue
            if not item.get("high") or not item.get("low"):
                continue
            maxima = round(float(item["high"]), 1)
            minima = round(float(item["low"]), 1)
            if 3000 < minima < maxima < 9000:
                extremos = {
                    "maximaAnterior": maxima,
                    "minimaAnterior": minima,
                    "referencia": dia_referencia.strftime("%d/%m/%Y"),
                    "contrato": "WDO (mini)",
                    "simbolo": simbolo,
                    "fonte": (f"brapi {simbolo} · máxima/mínima "
                              f"do mini {dia_referencia:%d/%m} (fallback)"),
                }
                print(f"[extremos] mini {maxima}/{minima} "
                      f"({extremos['fonte']})", flush=True)
                return extremos
        print(f"[extremos] brapi {simbolo} sem máxima/mínima de "
              f"{dia_referencia}", flush=True)
    except Exception as e:
        print(f"[extremos] erro brapi: {e}", flush=True)
    return None


def _dxy_fechamento_anterior(dia_operacao):
    """Previous daily close from the same Biquote DXY feed."""
    try:
        bars = _biquote_bars("DXY", "1d", limit=20)
        anteriores = []
        for bar in bars:
            opened = datetime.fromisoformat(bar["openTime"].replace("Z", "+00:00"))
            if opened.date() < dia_operacao and not bar.get("isOpen", True):
                close = float(bar["close"])
                if close > 0:
                    anteriores.append((opened.date(), close))
        if not anteriores:
            return None, None
        data_ref, fechamento = max(anteriores, key=lambda x: x[0])
        return fechamento, data_ref
    except Exception as e:
        print(f"[dxy] fechamento anterior Biquote indisponível: {e}", flush=True)
        return None, None


def buscar_dxy_0855(dia_operacao):
    """Yahoo DX-Y.NYB exact M5 candle, independently cross-checked by Biquote."""
    prev_close, prev_data = _dxy_fechamento_anterior(dia_operacao)
    if prev_close is None or prev_close <= 0 or prev_data is None:
        return None, None
    try:
        bar, inicio, fim = _biquote_candle("DXY", dia_operacao, dtime(8, 50), 5)
        if not bar:
            print(f"[dxy] Biquote ainda sem vela fechada 08:50-08:55 em {dia_operacao}", flush=True)
            return None, None
        close = float(bar["close"])

        # Segunda fonte: mesma vela e mesmo instante no Yahoo DX-Y.NYB.
        # Do not accept an approximate, previous, or following candle.
        hist = yf.Ticker("DX-Y.NYB").history(period="5d", interval="5m")
        yahoo_close = None
        if hist is not None and not hist.empty:
            for idx, row in hist.iterrows():
                local = idx.astimezone(BRT)
                if local.date() == dia_operacao and local.time() == dtime(8, 50):
                    yahoo_close = float(row["Close"])
                    break
        if yahoo_close is None or yahoo_close <= 0:
            print("[dxy] waiting for Yahoo to publish the exact candle for independent confirmation", flush=True)
            return None, None
        diferenca = abs(close - yahoo_close)
        if diferenca > 0.03:
            print(
                f"[dxy] source divergence: Biquote={close:.5f}, Yahoo={yahoo_close:.5f}, "
                f"difference={diferenca:.5f}; value not frozen",
                flush=True,
            )
            return None, None

        variacao_bruta = (yahoo_close / prev_close - 1.0) * 100.0
        variacao = round(variacao_bruta, 2)
        fonte = (
            f"Yahoo DX-Y.NYB M5 {inicio:%H:%M}-{fim:%H:%M} BRT "
            f"close={yahoo_close:.3f}; Biquote DXY (Broker 1) same candle={close:.3f} "
            f"(dif={diferenca:.3f}); fechamento anterior Biquote {prev_data:%d/%m}={prev_close:.3f} "
            f"; variacao baseada no fechamento Yahoo={variacao_bruta:+.6f}%"
        )
        print(f"[dxy] validado {variacao:+.2f}% ({fonte})", flush=True)
        return variacao, fonte
    except Exception as e:
        print(f"[dxy] collection/validation error: {e}", flush=True)
        return None, None


def buscar_dxy_proxy():
    try:
        hist = yf.Ticker("DX-Y.NYB").history(period="7d", interval="1d")
        if hist is None or len(hist) < 2:
            return None, None
        ultimo = float(hist["Close"].iloc[-1])
        anterior = float(hist["Close"].iloc[-2])
        var = round(((ultimo - anterior) / anterior) * 100, 2)
        fonte = (
            f"PROXY · variação diária {hist.index[-1].date():%d/%m} "
            "(valor real só às 08:55 do dia de operação)"
        )
        return var, fonte
    except Exception:
        return None, None


PARAMS_FILE = DATA_DIR / "params_frozen.json"
_DOL_TENTATIVA = [0.0]
_BASE_RETRY_AT = [0.0]
_EXTREMOS_TENTATIVA = [0.0]


def operacao_alvo(agora):
    """Pregão que os parâmetros exibidos devem servir.

    Regra do Rosano: a base é coletada às 20h de dia útil e serve o
    próximo pregão; durante o pregão (antes das 20h) vale a base
    coletada às 20h do dia útil anterior. Fim de semana/feriado já
    aponta para o próximo pregão.
    """
    hoje = agora.date()
    if dia_util_b3(hoje):
        if agora.time() >= dtime(20, 0):
            return proximo_dia_util(hoje + timedelta(days=1))
        return hoje
    return proximo_dia_util(hoje)


def coletar_base(dia_operacao):
    """Collect the four fixed parameters (without DXY) for the target session."""
    dia_referencia = ultimo_dia_util(dia_operacao)
    dol, fonte_dol, contrato_dol = buscar_dolar_futuro(dia_referencia)
    taxa, fonte_taxa = buscar_taxa_di()
    ptax_quote = _buscar_ptax_quote(dia_referencia)
    ptax = ptax_quote["pontos"] if ptax_quote else None
    spot, fonte_spot = buscar_comercial_fechamento(dia_referencia)
    if spot is not None:
        comercial, fonte_com = spot, fonte_spot
    else:
        # PTAX permanece como referência separada; não substitui o spot
        # comercial do intervalo exato 16:55–17:00 BRT.
        comercial = None
        fonte_com = "unavailable: exact 16:55-17:00 USD/BRL spot candle not available"

    vencimento_dol = (contrato_dol or {}).get("expirationDate")
    dias_di = calcular_dias_di(dia_operacao, vencimento_dol)
    fonte_dias = (
        f"B3 calendar · {contrato_dol['symbol']} vencimento {vencimento_dol}"
        if contrato_dol and dias_di is not None
        else "indisponível: vencimento do contrato DOL não confirmado"
    )
    checks = []
    if spot is not None and ptax is not None:
        diff_ptax = abs(spot - ptax)
        checks.append(
            f"USD/BRL spot 17h vs PTAX BCB de referência: delta {diff_ptax:.2f} pts; "
            "horários distintos, não é validação de divergência"
        )
    if dol is not None and comercial is not None:
        diff = dol - comercial
        if taxa is not None and dias_di is not None and dias_di > 0:
            fair = comercial * ((1 + taxa / 100) ** (dias_di / 252))
            carry = round(fair - comercial)
            if diff < 0 and taxa > 3:
                checks.append("ALERTA anti-inversao: DOL abaixo do spot com DI alta")
            elif abs(diff - carry) > 30:
                checks.append(f"ALERTA: DOL {diff:+.1f} pts vs spot diverge do carry teorico {carry:+d}; conferir fechamento vs ajuste")
            else:
                checks.append(f"Anti-inversao OK: DOL {diff:+.1f} pts vs spot (carry teorico {carry:+d})")
        elif diff < 0:
            checks.append("ALERTA: DOL abaixo do spot; conferir inversao")

    extremos = buscar_extremos_mini(dia_referencia)
    return {
        "extremos": extremos,
        "operacao": dia_operacao.isoformat(),
        "referencia": dia_referencia.isoformat(),
        "coletadoEm": datetime.now(BRT).strftime("%d/%m/%Y %H:%M BRT"),
        "values": {"DOLAnterior": dol, "TaxaDI": taxa, "USDComercial": comercial, "DiasDI": dias_di},
        "dolContract": contrato_dol,
        "sources": {"DOLAnterior": fonte_dol, "USDComercial": fonte_com, "PTAX": ptax,
                    "TaxaDI": fonte_taxa, "DiasDI": fonte_dias,
                    "extremos": (extremos or {}).get("fonte")},
        "checks": checks,
    }


def _load_params_store():
    try:
        return json.loads(PARAMS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_params_store(store):
    try:
        PARAMS_FILE.write_text(
            json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception as e:
        print(f"[params] erro ao salvar: {e}", flush=True)


def montar_params(store):
    base = store.get("base") or {}
    dxy = store.get("dxy") or {}
    anterior = store.get("dxyAnterior") or {}
    values = base.get("values") or {}
    dxy_ok = dxy.get("operacao") == base.get("operacao") and dxy.get("value") is not None
    dxy_anterior_data = anterior.get("operacao") or ""
    referencia = base.get("referencia") or ""
    operacao = base.get("operacao") or ""
    manual_store = (load_config().get("manualParams") or {})
    manual_values = manual_store.get("values") or {}
    if manual_store.get("operacao") != operacao:
        manual_values = {}
    dxy_manual = "DXY0855" in manual_values
    dxy_display = manual_values.get("DXY0855") if dxy_manual else (dxy.get("value") if dxy_ok else anterior.get("value"))
    fmt_data = lambda iso: datetime.fromisoformat(iso).strftime("%d/%m/%Y") if iso else "-"
    fontes = base.get("sources") or {}
    fonte_com = fontes.get("USDComercial") or ""
    manual_source = "MANUAL - definido nas Configuracoes"
    def shown_value(key):
        return manual_values[key] if key in manual_values else values.get(key)
    def shown_source(key, fallback=None):
        return manual_source if key in manual_values else (fontes.get(key) or fallback or "")
    return {
        "diaReferencia": fmt_data(referencia), "diaOperacao": fmt_data(operacao),
        "atualizadoEm": base.get("coletadoEm") or "-", "fixo": True,
        "regra": "Base fixa coletada as 20h de dia util; DXY0855 fecha as 08:55 BRT",
        "dxyColetadoEm": dxy.get("coletadoEm") if dxy_ok else None,
        "dxyFinal": dxy_ok and not dxy_manual, "dxyFonte": manual_source if dxy_manual else (dxy.get("source") if dxy_ok else None),
        "dxyAnteriorData": fmt_data(dxy_anterior_data) if dxy_anterior_data else None,
        "dxyAnteriorFonte": anterior.get("source") or None,
        "dxyAnteriorColetadoEm": anterior.get("coletadoEm") or None,
        "operacaoIso": operacao,
        "items": [
            {"key": "DOLAnterior", "value": shown_value("DOLAnterior"), "unit": "pontos",
             "source": shown_source("DOLAnterior", "fechamento do DOL cheio ainda n\u00e3o validado")},
            {"key": "DXY0855", "value": dxy_display, "unit": "%",
             "source": manual_source if dxy_manual else (dxy.get("source") if dxy_ok else anterior.get("source") or "aguardando vela exata Yahoo 08:50-08:55 BRT"),
             "badge": "MANUAL" if dxy_manual else "REAL 08:55" if dxy_ok else "\u00daLTIMO PREG\u00c3O" if dxy_display is not None else "PENDENTE"},
            {"key": "TaxaDI", "value": shown_value("TaxaDI"), "unit": "% a.a.",
             "source": shown_source("TaxaDI", "BCB SGS 12 + SGS 4389")},
            {"key": "USDComercial", "value": shown_value("USDComercial"), "unit": "pontos", "source": shown_source("USDComercial", fonte_com)},
            {"key": "DiasDI", "value": shown_value("DiasDI"), "unit": "preg\u00f5es", "source": shown_source("DiasDI", "B3 calendar + vencimento DOL")},
        ],
        "extremos": base.get("extremos"), "sources": fontes, "checks": base.get("checks") or [],
        "manualParams": {"active": bool(manual_values), "values": dict(manual_values), "operacao": operacao},
    }


def atualizar_params_agendados():
    """Aplica a regra de horários e devolve os parâmetros para exibição.

    - Base: só (re)coleta quando o pregão alvo muda — na prática às
      20h de dia útil (ou na primeira subida/recuperação, uma vez).
    - DXY0855: só coleta no dia da operação, a partir das 08:55 BRT
      (vela de 5 min 08:50–08:55 fechada), tentando de novo a cada
      30s (params_loop) até a vela exata aparecer no Yahoo — o delay
      da fonte atrasa a publicação, nunca autoriza vela errada.
      Depois de capturado fica fixo o resto do dia. Sem proxy
      mudando na tela e sem refresh manual.
    """
    agora = datetime.now(BRT)
    alvo = operacao_alvo(agora)
    store = _load_params_store()
    changed = False

    base = store.get("base") or {}
    fontes_base = base.get("sources") or {}
    valores_base_iniciais = base.get("values") or {}
    taxa_fonte_antiga = (
        valores_base_iniciais.get("TaxaDI") is not None
        and "SGS 4389" not in (fontes_base.get("TaxaDI") or "")
    )
    dol_source = fontes_base.get("DOLAnterior") or ""
    dol_source_lower = dol_source.lower()
    dol_source_valid = (
        (dol_source.startswith("Mesa do Dólar DOL") and "último negócio" in dol_source_lower)
        or (dol_source.startswith("brapi Pro DOL") and "close (last trade)" in dol_source_lower)
        or dol_source.startswith("Investing.com DOL")
        or (dol_source_lower.startswith("noticias agricolas") and "b3" in dol_source_lower
            and "fechamento 10/12/2026" in dol_source_lower and "dolf27" in dol_source_lower)
    )
    dol_fonte_antiga = (
        valores_base_iniciais.get("DOLAnterior") is not None and not dol_source_valid
    )
    usd_source = fontes_base.get("USDComercial") or ""
    usd_fonte_antiga = (
        valores_base_iniciais.get("USDComercial") is not None
        and not (
            usd_source.startswith("Biquote USDBRL (Broker 1) M5 16:55-17:00 BRT")
            and "Yahoo BRL=X same candle" in usd_source
        )
    )

    # Create the frozen base on first startup / target-session rollover.
    # If a source migration is required, refresh once; never recollect every loop.
    base_recoletada = False
    if not base or base.get("operacao") != alvo.isoformat():
        base = coletar_base(alvo)
        store["base"] = base
        changed = True
        base_recoletada = True
    elif taxa_fonte_antiga or dol_fonte_antiga or usd_fonte_antiga:
        base = coletar_base(alvo)
        store["base"] = base
        changed = True
        base_recoletada = True

    base_values = base.setdefault("values", {})
    base_sources = base.setdefault("sources", {})
    dol_contract = base.get("dolContract") or {}
    manual_config = load_config().get("manualParams") or {}
    manual_days = (
        manual_config.get("operacao") == alvo.isoformat()
        and "DiasDI" in (manual_config.get("values") or {})
    )
    if base_values.get("DiasDI") is not None and not dol_contract.get("expirationDate") and not manual_days:
        base_values["DiasDI"] = None
        base_sources["DiasDI"] = "indisponível: vencimento do contrato DOL não confirmado"
        changed = True
        store["base"] = base
    # Investing é provisório: não congela. Revalida a cada 5 min até a
    # brapi Pro (close = último negócio) confirmar — o EOD dela pode sair
    # depois das 20h (14/12/2026: às 20h não tinha, Investing deu 5791
    # contra 5787,0 reais e o valor errado ficou congelado).
    dol_provisorio = (base_sources.get("DOLAnterior") or "").startswith("Investing.com DOL")
    needs_dol = base_values.get("DOLAnterior") is None or dol_provisorio
    needs_expiry = not manual_days and base_values.get("DiasDI") is None and not dol_contract.get("expirationDate")
    if needs_dol or needs_expiry:
        if base_recoletada:
            _DOL_TENTATIVA[0] = time.time()
        elif time.time() - _DOL_TENTATIVA[0] >= 300:
            _DOL_TENTATIVA[0] = time.time()
            referencia_iso = base.get("referencia") or ultimo_dia_util(alvo).isoformat()
            dia_referencia = date.fromisoformat(referencia_iso)
            dol, fonte_dol, contrato = buscar_dolar_futuro(dia_referencia)
            if (dol_provisorio and fonte_dol
                    and fonte_dol.startswith("Investing.com DOL")):
                # Ainda só o provisório: mantém e tenta de novo em 5 min.
                dol = None
                print("[params] DOL provisório (Investing); revalidando em 5 min",
                      flush=True)
            if dol is not None and (needs_dol or contrato):
                if needs_dol:
                    base_values["DOLAnterior"] = dol
                    base_sources["DOLAnterior"] = fonte_dol
                base["dolContract"] = contrato
                if contrato and contrato.get("expirationDate"):
                    dias = calcular_dias_di(alvo, contrato["expirationDate"])
                    base_values["DiasDI"] = dias
                    base_sources["DiasDI"] = (
                        f"B3 calendar · {contrato['symbol']} vencimento {contrato['expirationDate']}"
                        if dias is not None else "indisponível: vencimento não é pregão B3"
                    )
                elif needs_dol and base_values.get("DiasDI") is None:
                    base_values["DiasDI"] = None
                    base_sources["DiasDI"] = "indisponível: vencimento do contrato DOL não confirmado"
                base["coletadoEm"] = datetime.now(BRT).strftime("%d/%m/%Y %H:%M BRT")
                base.setdefault("checks", []).append(
                    f"DOL/contrato atualizado por retry brapi/Mesa em {base['coletadoEm']}"
                )
                store["base"] = base
                changed = True
                print(f"[params] DOLAnterior atualizado: {dol:.1f} ({fonte_dol})", flush=True)
            else:
                print("[params] DOL/expiração ainda indisponível; nova tentativa em 5 min", flush=True)

    missing_di = base_values.get("TaxaDI") is None
    missing_spot = base_values.get("USDComercial") is None
    if base_recoletada:
        _BASE_RETRY_AT[0] = time.monotonic()
    elif (missing_di or missing_spot) and time.monotonic() - _BASE_RETRY_AT[0] >= 300:
        _BASE_RETRY_AT[0] = time.monotonic()
        if missing_di:
            value, source = buscar_taxa_di()
            if value is not None:
                base_values["TaxaDI"], base_sources["TaxaDI"] = value, source
                changed = True
        if missing_spot:
            day = date.fromisoformat(base["referencia"])
            value, source = buscar_comercial_fechamento(day)
            if value is not None:
                base_values["USDComercial"], base_sources["USDComercial"] = value, source
                changed = True

    dxy = store.get("dxy") or {}
    dxy_source = dxy.get("source") or ""
    dxy_source_valid = (
        (dxy_source.startswith("Biquote DXY (Broker 1) M5") and "Yahoo DX-Y.NYB same candle" in dxy_source)
        or (dxy_source.startswith("Yahoo DX-Y.NYB M5") and "Biquote DXY (Broker 1) same candle" in dxy_source)
    )
    if (
        dxy.get("operacao") == alvo.isoformat()
        and dxy.get("value") is not None
        and not dxy_source_valid
    ):
        # Migration: keep only exact Yahoo/Biquote cross-validated candles.
        store["dxy"] = {}
        dxy = {}
        changed = True
    if (
        alvo == agora.date()
        and agora.time() >= dtime(8, 55)
        and dxy.get("operacao") != alvo.isoformat()
    ):
        valor, fonte = buscar_dxy_0855(alvo)
        if valor is not None:
            store["dxy"] = {
                "operacao": alvo.isoformat(),
                "value": valor,
                "source": fonte,
                "coletadoEm": agora.strftime("%d/%m/%Y %H:%M BRT"),
            }
            changed = True

    if changed:
        _save_params_store(store)
    return montar_params(store)



# ============================================================
# NIVEIS DO INDICADOR CHARRAL FRAJOLA
# Fórmulas replicadas exatamente do arquivo do indicador:
#   AberturaParidade = DOLAnterior * (1 + DXY0855/100)
#   TaxaOver = ((TaxaDI+1)^(1/DiasUteisAno) - 1) * DiasDI
#   PrecoJusto = USDComercial * (1 + TaxaOver/100)
#   Maxima = AberturaParidade * (1 + TaxaOver/100) + AjusteF10
#   Minima = AberturaParidade * (1 + TaxaOver/100) - AjusteF10
# ============================================================
DIAS_UTEIS_ANO = 253
AJUSTE_F10 = 24


def compute_levels(params):
    if not params:
        return None
    values = {i["key"]: i["value"] for i in params.get("items", [])}
    dol = values.get("DOLAnterior")
    # Antes das 08:55 os níveis são provisórios, calculados com o DXY
    # do último pregão (como na planilha do Rosano); às 08:55 fecham
    # com o DXY0855 real do dia.
    dxy = values.get("DXY0855")
    provisorio = not params.get("dxyFinal")
    taxa = values.get("TaxaDI")
    comercial = values.get("USDComercial")
    dias = values.get("DiasDI")
    if dol is None or taxa is None or comercial is None or dias is None:
        return None
    dol, comercial = int(dol), int(comercial)
    taxa_over = ((taxa + 1) ** (1.0 / DIAS_UTEIS_ANO) - 1) * dias
    preco_justo = comercial * (1 + taxa_over / 100)
    abertura = maxima = minima = None
    if dxy is not None:
        abertura = dol * (1 + dxy / 100)
        centro = abertura * (1 + taxa_over / 100)
        maxima = centro + AJUSTE_F10
        minima = centro - AJUSTE_F10
    return {
        "abertura": round(abertura, 1) if abertura is not None else None,
        "precoJusto": round(preco_justo, 1),
        "maxima": round(maxima, 1) if maxima is not None else None,
        "minima": round(minima, 1) if minima is not None else None,
        "taxaOver": round(taxa_over, 8),
        "ajusteF10": AJUSTE_F10,
        "diasUteisAno": DIAS_UTEIS_ANO,
        "aguardandoDxy": dxy is None,
        "provisorio": provisorio and dxy is not None,
        "basis": round(dol - comercial),
    }


def fetch_spot():
    """Fresh USD/BRL live quote from Biquote; Yahoo is a freshness-checked fallback."""
    try:
        r = requests.get(
            "https://biquote.io/api/USDBRL?allowStale=false",
            timeout=10, headers=HEADERS,
        )
        r.raise_for_status()
        tick = r.json()
        age = float(tick.get("quoteAgeSeconds", 999999))
        if (
            tick.get("symbol") == "USDBRL"
            and tick.get("marketState") == "open"
            and not tick.get("stale", True)
            and age <= 60
            and float(tick.get("bid", 0)) > 0
            and float(tick.get("ask", 0)) > 0
        ):
            return {
                "bid": float(tick["bid"]),
                "ask": float(tick["ask"]),
                "timestamp": tick.get("timestamp"),
                "source": "Biquote USDBRL (Broker 1)",
                "quoteAgeSeconds": age,
            }
        raise ValueError(f"Biquote quote not fresh/open (age={age}, state={tick.get('marketState')})")
    except Exception as e:
        print(f"[spot] Biquote live unavailable: {e}; trying Yahoo BRL=X", flush=True)

    try:
        hist = yf.Ticker("BRL=X").history(period="1d", interval="5m")
        if hist is not None and not hist.empty:
            last = hist.iloc[-1]
            ts = hist.index[-1].to_pydatetime()
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=BRT)
            age = (datetime.now(ts.tzinfo) - ts).total_seconds()
            close = float(last["Close"])
            if -30 <= age <= 600 and close > 0:
                return {
                    "bid": close,
                    "ask": close,
                    "timestamp": ts.isoformat(),
                    "source": "Yahoo BRL=X 5m fallback",
                    "quoteAgeSeconds": max(0.0, age),
                }
            print(f"[spot] Yahoo BRL=X stale ({age:.0f}s); quote rejected", flush=True)
    except Exception as e:
        print(f"[spot] Yahoo BRL=X fallback failed: {e}", flush=True)
    return None


def fetch_mesa_futuro():
    try:
        r = requests.get(
            "https://mesadodolar.com.br/api/v1/futuro",
            timeout=10, headers=HEADERS,
        )
        r.raise_for_status()
        dados = r.json()["dados"]
        mn = dados["mais_negociado"]
        venc = (dados.get("vencimentos") or [{}])[0]
        ultimo = venc.get("ultimo_negocio_em")
        idade_segundos = None
        stale = True
        if ultimo:
            dt_ultimo = datetime.fromisoformat(
                ultimo.replace("Z", "+00:00")
            ).astimezone(BRT)
            agora_brt = datetime.now(BRT)
            idade_segundos = max(0, int((agora_brt - dt_ultimo).total_seconds()))
            stale = dt_ultimo.date() != agora_brt.date() or idade_segundos > 25 * 60
        return {
            "simbolo": mn.get("simbolo"),
            "preco": round(float(mn["preco"]) * 1000) if mn.get("preco") else None,
            "ultimoNegocioEm": ultimo,
            "minimo": round(float(venc["minimo"]) * 1000, 1) if venc.get("minimo") else None,
            "maximo": round(float(venc["maximo"]) * 1000, 1) if venc.get("maximo") else None,
            "consultadoEm": mn.get("consultado_em"),
            "idadeSegundos": idade_segundos,
            "stale": stale,
            "staleReason": "último negócio fora do pregão atual ou com mais de 25 min" if stale else None,
            "atraso": "B3 público · 15 min de atraso",
        }
    except Exception as e:
        print(f"[mesa] {e}", flush=True)
        return None


_BASIS_LIVE = [None, None]


def calibrar_basis(mesa):
    """Basis real do dia: futuro B3 (atrasado 15 min) menos o spot
    daquele mesmo horário, tirado do histórico de amostras de spot.
    Sem isso o preço estimado fica ~15 pts fora e gera toque falso."""
    try:
        today = datetime.now(BRT).date()
        key = (today, (mesa or {}).get("simbolo"))
        if _BASIS_LIVE[0] != key:
            _BASIS_LIVE[:] = [key, None]
        if not mesa or not mesa.get("preco") or not mesa.get("ultimoNegocioEm"):
            return _BASIS_LIVE[1]
        ts = datetime.fromisoformat(
            mesa["ultimoNegocioEm"].replace("Z", "+00:00")).timestamp()
        if datetime.fromtimestamp(ts, BRT).date() != today:
            return _BASIS_LIVE[1]
        ini = datetime.fromtimestamp(ts - 300, UTC).isoformat()
        fim = datetime.fromtimestamp(ts + 300, UTC).isoformat()
        conn = sqlite3.connect(DATA_DIR / "sischarral.db")
        _ensure_price_log(conn)
        # Spot PURO logado na hora: derivar o spot do preço estimado
        # (row - basis congelado) era autorreferente — depois que o
        # basis calibrado entrava nos logs, a conta devolvia o basis
        # congelado de sexta (59) e o estimado ficava ~30 pts fora.
        row = conn.execute(
            "SELECT spot FROM price_log WHERE ts BETWEEN ? AND ? "
            "AND spot IS NOT NULL "
            "ORDER BY ABS(strftime('%s', ts) - ?) LIMIT 1",
            (ini, fim, ts)).fetchone()
        conn.close()
        if not row:
            return _BASIS_LIVE[1]
        spot_entao = row[0]
        basis = mesa["preco"] - spot_entao
        if 0 <= basis <= 120:
            _BASIS_LIVE[1] = round(basis, 1)
    except Exception as e:
        print(f"[basis] {e}", flush=True)
    return _BASIS_LIVE[1]


def price_loop():
    mesa = None
    last_spot = read_market_reference("spot")
    ptax_retry_at = 0
    cycle = 0
    while True:
        try:
            cycle += 1
            spot = fetch_spot()
            if spot:
                reference = {"value": round(spot["bid"] * 1000, 1),
                             "observedAt": spot["timestamp"], "source": spot.get("source")}
                if reference != last_spot:
                    last_spot = reference
                    save_market_reference("spot", last_spot)
            if cycle % 4 == 1 or mesa is None:
                fetched = fetch_mesa_futuro()
                if fetched:
                    mesa = fetched
            with LOCK:
                params = STATE.get("params")
            levels = compute_levels(params)
            estimado = None
            basis_usado = levels["basis"] if levels else None
            if spot and levels:
                basis_live = calibrar_basis(mesa)
                if basis_live is not None:
                    basis_usado = basis_live
                estimado = round(spot["bid"] * 1000 + basis_usado)
            # Trava de sanidade: com o futuro B3 (mesa, atraso ~15 min)
            # fresco, o estimado não pode estar longe dele. Se estiver,
            # o basis/spot está errado e alerta de toque vira ruído —
            # suspende WhatsApp de toque/aproximação até recalibrar.
            confiavel = bool(
                estimado is not None and spot is not None and levels is not None
                and mesa is not None and not mesa.get("stale", True)
                and wdo_session(datetime.now(BRT))[1]
            )
            divergencia_mesa = None
            if confiavel and mesa and mesa.get("preco") and mesa.get("ultimoNegocioEm"):
                try:
                    mesa_dt = datetime.fromisoformat(
                        mesa["ultimoNegocioEm"].replace("Z", "+00:00")
                    ).astimezone(BRT)
                    mesa_age = (datetime.now(BRT) - mesa_dt).total_seconds()
                    if mesa_dt.date() != datetime.now(BRT).date() or mesa_age > 25 * 60:
                        confiavel = False
                    else:
                        divergencia_mesa = round(estimado - mesa["preco"], 1)
                        confiavel = abs(divergencia_mesa) <= 15
                except Exception:
                    confiavel = False
            else:
                confiavel = False
            with LOCK:
                bias_now = STATE.get("bias")
                agenda_now = STATE.get("agenda")
                STATE["levels"] = levels
                STATE["price"] = {
                    "spot": round(spot["bid"] * 1000, 1) if spot else None,
                    "spotTimestamp": spot["timestamp"] if spot else None,
                    "spotFonte": spot.get("source") if spot else None,
                    "spotAgeSeconds": spot.get("quoteAgeSeconds") if spot else None,
                    "lastSpot": last_spot or None,
                    "basis": basis_usado,
                    "estimadoWdo": estimado,
                    "confiavel": confiavel,
                    "divergenciaMesa": divergencia_mesa,
                    "mesa": mesa,
                    "atualizadoEm": datetime.now(BRT).strftime("%H:%M:%S BRT"),
                }
            extremos = compute_extremos(params)
            spot_age = spot.get("quoteAgeSeconds") if spot else None
            estimado_ok = bool(estimado is not None and spot is not None
                and (spot_age is None or spot_age <= 600)
                and basis_usado is not None and 0 <= basis_usado <= 120
                and wdo_session(datetime.now(BRT))[1])
            with LOCK:
                if isinstance(STATE.get("price"), dict):
                    STATE["price"]["estimadoConfiavel"] = estimado_ok
                    STATE["price"]["mesaStale"] = bool(not mesa or mesa.get("stale", True))
            vtc = update_vtc(estimado if estimado_ok else None)
            items = all_levels(levels, extremos, vtc)
            with LOCK:
                STATE["extremos"] = extremos
                STATE["vtc"] = vtc
                STATE["levelsAll"] = items
            if spot and wdo_session(datetime.now(BRT))[1]:
                log_price(estimado if estimado_ok else None, round(spot["bid"] * 1000, 1))
            evaluate_level_alerts(estimado, levels, bias_now, items, confiavel)
            update_touch_outcomes(estimado if estimado_ok else None)
            maybe_preopen(params, levels, bias_now, agenda_now)
            if time.monotonic() >= ptax_retry_at:
                ptax_retry_at = time.monotonic() + 900
                ensure_previous_ptax(datetime.now(BRT))
        except Exception as e:
            print(f"[price] {e}", flush=True)
        time.sleep(15)





# ============================================================
# AMOSTRAS DE SPOT PARA CALIBRAR O BASIS
# ============================================================
_LAST_PRICE_LOG = [0.0]


def _ensure_price_log(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS price_log "
        "(ts TEXT, price REAL, spot REAL)"
    )
    cols = [r[1] for r in conn.execute("PRAGMA table_info(price_log)")]
    if "spot" not in cols:
        conn.execute("ALTER TABLE price_log ADD COLUMN spot REAL")


def log_price(price, spot_pts=None):
    if spot_pts is None or time.time() - _LAST_PRICE_LOG[0] < 14:
        return
    _LAST_PRICE_LOG[0] = time.time()
    try:
        conn = _db()
        _ensure_price_log(conn)
        conn.execute(
            "INSERT INTO price_log (ts, price, spot) VALUES (?, ?, ?)",
            (datetime.now(UTC).isoformat(), price, spot_pts),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[price-log] {e}", flush=True)


def price_history():
    try:
        conn = _db()
        conn.execute(
            "CREATE TABLE IF NOT EXISTS price_log (ts TEXT, price REAL)"
        )
        rows = conn.execute(
            "SELECT ts, price FROM price_log WHERE price IS NOT NULL ORDER BY ts DESC LIMIT 6000"
        ).fetchall()
        conn.close()
        points = []
        for ts, price in reversed(rows):
            dt = datetime.fromisoformat(ts).astimezone(BRT)
            points.append({
                "time": dt.strftime("%H:%M"),
                "date": dt.strftime("%d/%m"),
                "epoch": int(dt.timestamp()),
                "price": price,
            })
        return points
    except Exception:
        return []


# Velas do USD/BRL independentes dos parâmetros do futuro e do coletor de ticks.
def wdo_hours(day):
    opens = dtime(13) if day == easter(day.year) - timedelta(days=46) else dtime(9)
    return datetime.combine(day, opens, BRT), datetime.combine(day, dtime(18, 30), BRT)


def wdo_session(now):
    opens, closes = wdo_hours(now.date())
    if dia_util_b3(now.date()) and now >= opens:
        return now.date(), now < closes
    return ultimo_dia_util(now.date()), False


def parse_spot_candles(rows, start, end):
    candles = {}
    for epoch, values in rows:
        try:
            if epoch % 60 or not start.timestamp() <= epoch < end.timestamp():
                continue
            opened, high, low, close = (round(float(value) * 1000, 2) for value in values)
            if 3000 < low <= min(opened, close) <= max(opened, close) <= high < 9000:
                candles[int(epoch)] = {
                    "time": int(epoch), "open": opened, "high": high, "low": low, "close": close,
                }
        except (TypeError, ValueError, OverflowError):
            continue
    return [candles[epoch] for epoch in sorted(candles)]


def fetch_chart_session(day, now, cached):
    start, closes = wdo_hours(day)
    end = min(closes, now.replace(second=0, microsecond=0))
    if start >= end:
        return None

    yahoo_source = "Yahoo BRL=X"
    old = cached.get("candles", []) if cached.get("session") == day.isoformat() else []
    try:
        data = _yahoo_chart_data("BRL=X", start, end, "1m")
        quote = (data.get("indicators", {}).get("quote") or [{}])[0]
        timestamps = data.get("timestamp") or []
        values = (quote.get(key) or [] for key in ("open", "high", "low", "close"))
        yahoo = parse_spot_candles(zip(timestamps, zip(*values)), start, end)
    except (requests.RequestException, ValueError, TypeError) as exc:
        print(f"[chart] Yahoo: {type(exc).__name__}", flush=True)
        yahoo = []

    def snapshot(source, candles):
        return {"session": day.isoformat(), "sessionStart": int(start.timestamp()),
                "source": source, "candles": candles}

    expected_count = (end - start).total_seconds() / 60
    if (yahoo and len(yahoo) >= expected_count * 0.9
            and end.timestamp() - yahoo[-1]["time"] <= 5 * 60
            and (not old or yahoo[-1]["time"] >= old[-1]["time"])):
        return snapshot(yahoo_source, yahoo)

    primary = "Biquote USDBRL"
    primary_cache = old if cached.get("source") == primary else []
    since = datetime.fromtimestamp(primary_cache[-1]["time"], BRT) if primary_cache else start
    spot_rows = []
    try:
        while since < end:
            until = min(since + timedelta(minutes=285), end)
            for bar in _biquote_bars("USDBRL", "1m", since, until, limit=300):
                if bar.get("isOpen") is not False or not bar.get("tickVolume", 0):
                    continue
                try:
                    epoch = datetime.fromisoformat(bar["openTime"]).timestamp()
                    spot_rows.append((epoch, [bar.get(k) for k in ("open", "high", "low", "close")]))
                except (KeyError, TypeError, ValueError):
                    continue
            since = until
    except (requests.RequestException, ValueError, TypeError) as exc:
        print(f"[chart] Biquote: {type(exc).__name__}", flush=True)

    collected = parse_spot_candles(spot_rows, start, end)
    combined = {bar["time"]: bar for bar in primary_cache + collected}
    candles = [combined[t] for t in sorted(combined)]
    source = primary
    if yahoo and (not candles or yahoo[-1]["time"] >= candles[-1]["time"]):
        candles, source = yahoo, yahoo_source
    if not candles or (old and old[-1]["time"] > candles[-1]["time"]):
        return None
    return snapshot(source, candles)


def chart_loop():
    while True:
        delay = 60
        try:
            now = datetime.now(BRT)
            day, market_open = wdo_session(now)
            _, closes = wdo_hours(day)
            with LOCK:
                cached = STATE.get("chart") or {}
            last = (cached.get("candles") or [{}])[-1].get("time", 0)
            if market_open or last < closes.timestamp() - 60:
                result = fetch_chart_session(day, now, cached)
                if not result and not cached:
                    result = fetch_chart_session(ultimo_dia_util(day), now, {})
                if result:
                    with LOCK:
                        STATE["chart"] = result
            if not market_open and not dtime(8, 55) <= now.time() <= dtime(18, 45):
                delay = 300
        except Exception as exc:
            print(f"[chart] {type(exc).__name__}: {exc}", flush=True)
        time.sleep(delay)


def wdo_minute_loop():
    """Collect closed one-minute bars only for the selected WDO contract."""
    cached = read_market_reference("wdo_minute")
    while True:
        now = datetime.now(BRT)
        day, market_open = wdo_session(now)
        symbol = _simbolo_wdo_vigente(day)
        start, closes = wdo_hours(day)
        end = min(closes, now.replace(second=0, microsecond=0))
        if cached.get("session") != day.isoformat() or cached.get("symbol") != symbol:
            cached = {"session": day.isoformat(), "symbol": symbol,
                      "sessionStart": int(start.timestamp()), "source": "Biquote · WDO", "candles": []}
        try:
            previous = cached["candles"]
            since = datetime.fromtimestamp(previous[-1]["time"], BRT) + timedelta(minutes=1) if previous else start
            bars = {row["time"]: row for row in previous}
            while since < end:
                until = min(since + timedelta(minutes=285), end)
                for bar in _biquote_bars(symbol, "1m", since, until, limit=300):
                    try:
                        stamp = int(datetime.fromisoformat(bar["openTime"].replace("Z", "+00:00")).timestamp())
                        o, h, low, c = (float(bar[key]) for key in ("open", "high", "low", "close"))
                        if (bar.get("isOpen") is False and float(bar.get("tickVolume", 0)) > 0
                                and stamp % 60 == 0 and since.timestamp() <= stamp < until.timestamp()
                                and 3000 < low <= min(o, c) <= max(o, c) <= h < 9000):
                            bars[stamp] = {"time": stamp, "open": o, "high": h, "low": low, "close": c}
                    except (TypeError, ValueError, KeyError):
                        continue
                since = until
            if len(bars) > len(previous):
                cached = {**cached, "candles": [bars[stamp] for stamp in sorted(bars)]}
                save_market_reference("wdo_minute", cached)
        except (requests.RequestException, ValueError, TypeError) as exc:
            print(f"[wdo m1] {type(exc).__name__}", flush=True)
        with LOCK:
            STATE["wdoMinute"] = cached
        time.sleep(45 if market_open else 300)


def chart_status(chart, now):
    day, market_open = wdo_session(now)
    _, closes = wdo_hours(day)
    result = {**(chart or {}), "expectedSession": day.isoformat(), "marketOpen": market_open}
    candles = result.get("candles") or []
    if not candles:
        return {**result, "status": "empty", "lastCandleAt": None}
    last = candles[-1]["time"]
    age = min(now.timestamp(), closes.timestamp()) - last
    current = result["session"] == day.isoformat() and 0 <= age <= 5 * 60
    status = ("current" if market_open else "closed") if current else "delayed"
    return {**result, "status": status, "lastCandleAt": last}


def wdo_outlook(bias, chart, agenda, bcb_flag, quotes_error, updated_at, now):
    if not chart["marketOpen"]:
        return {"side": "wait", "reason": "Pregão B3 fechado."}
    if bcb_flag or ((agenda or {}).get("alert") or {}).get("level") in {"ambar", "vermelho", "pos"}:
        return {"side": "wait", "reason": "Leitura suspensa por evento de mercado."}
    collected = datetime.strptime(updated_at, "%d/%m/%Y %H:%M:%S BRT").replace(tzinfo=BRT) if updated_at else None
    if (not bias or quotes_error or not collected or now - collected > timedelta(minutes=2)
            or bias["freshPct"] < 60):
        return {"side": "wait", "reason": "Cobertura de cotações recentes insuficiente."}
    score = bias["score"]
    active_groups = {row["group"] for row in bias["signals"] if row["active"] and row["ageMin"] <= 15}
    if abs(score) < 25 or bias["concordance"] < 60 or len(active_groups) < 3:
        return {"side": "neutral", "reason": "Confluências insuficientes para apontar uma direção."}
    if chart["status"] != "current":
        return {"side": "wait", "reason": "Aguardando USD/BRL da sessão para confirmar o viés."}
    last = chart["candles"][-1]
    target = last["time"] - 30 * 60
    baseline = next((bar for bar in reversed(chart["candles"]) if bar["time"] <= target), None)
    if not baseline or target - baseline["time"] > 5 * 60:
        return {"side": "wait", "reason": "Aguardando 30 minutos de USD/BRL da sessão."}
    move = (last["close"] / baseline["close"] - 1) * 100
    if move * (1 if score > 0 else -1) < 0.05:
        return {"side": "neutral", "reason": "USD/BRL em 30 min ainda sem confirmação na mesma direção."}
    change = f"{move:+.2f}".replace(".", ",")
    return {"side": "buy" if score > 0 else "sell",
            "reason": f"Viés indicativo. USD/BRL {change}% em 30 min."}


def wdo_daily_outlook(chart, now):
    """Viés de fechamento para o próximo pregão, usando somente OHLC diário WDO."""
    candles = (chart or {}).get("candles") or []
    expected = (chart or {}).get("expectedSession")
    if len(candles) < 20 or not expected or candles[-1].get("date") != expected:
        return {"side": "wait", "reason": "Aguardando o fechamento diário mais recente do WDO na brapi; sem ele não há viés confirmado."}
    closes = [float(row["close"]) for row in candles if row.get("close") is not None]
    if len(closes) < 20:
        return {"side": "wait", "reason": "Histórico diário insuficiente para calcular a tendência do WDO."}
    sma5 = sum(closes[-5:]) / 5
    sma20 = sum(closes[-20:]) / 20
    momentum5 = closes[-1] / closes[-6] - 1
    latest = candles[-1]
    day_change = closes[-1] / float(latest.get("open") or closes[-1]) - 1
    if closes[-1] > sma5 > sma20 and momentum5 > 0 and day_change > 0:
        side = "buy"
    elif closes[-1] < sma5 < sma20 and momentum5 < 0 and day_change < 0:
        side = "sell"
    else:
        side = "neutral"
    label = {"buy": "alta", "sell": "baixa", "neutral": "mista"}[side]
    return {
        "side": side,
        "reason": (f"Viés diário {label} para o próximo pregão, pelo WDO {latest.get('date')}: "
                   f"fechamento {closes[-1]:.1f}, MM5 {sma5:.1f}, MM20 {sma20:.1f}, "
                   f"variação de 5 pregões {momentum5 * 100:+.2f}%. É leitura de fechamento, não sinal intradiário."),
    }


# ============================================================
# EXTREMOS (dia anterior) + VTC (pós-PTAX) + CONFLUÊNCIA DE NÍVEIS
# ============================================================
VTC_FILE = DATA_DIR / "vtc.json"
EXTREMO_DEFS = [
    ("ext1Sup", "Extremo 1 superior", -7.0, "max"),
    ("ext1Inf", "Extremo 1 inferior", 7.0, "min"),
    ("ext2Sup", "Extremo 2 superior", 11.0, "max"),
    ("ext2Inf", "Extremo 2 inferior", -11.0, "min"),
    ("ext3Sup", "Extremo 3 superior", 14.5, "max"),
    ("ext3Inf", "Extremo 3 inferior", -14.5, "min"),
]
VTC_DEFS = [
    ("vtcResBaixa", "VTC resistência baixa"),
    ("vtcResAlta", "VTC resistência alta"),
    ("vtcSupBaixa", "VTC suporte baixa"),
    ("vtcSupAlta", "VTC suporte alta"),
]
CONFLUENCE_RANGE = 7.0


def compute_extremos(params):
    raw = (params or {}).get("extremos") or {}
    maxima = raw.get("maximaAnterior")
    minima = raw.get("minimaAnterior")
    if not maxima or not minima:
        return None
    levels = {}
    for key, _name, offset, base in EXTREMO_DEFS:
        levels[key] = round((maxima if base == "max" else minima) + offset, 1)
    return {
        "maximaAnterior": maxima,
        "minimaAnterior": minima,
        "referencia": raw.get("referencia"),
        "contrato": raw.get("contrato") or "WDO (mini)",
        "fonte": raw.get("fonte"),
        "levels": levels,
    }


def display_market_references(params, chart, price, vtc):
    params = params or {}
    items = {item["key"]: item for item in params.get("items") or []}
    ref_date = params.get("diaReferencia")
    dol = items.get("DOLAnterior") or {}
    mesa = price.get("mesa") or {}
    spot = items.get("USDComercial") or {}
    references = {}
    if dol.get("value") is not None and dol.get("source") and ref_date:
        references["dol"] = {"value": dol["value"], "observedAt": ref_date,
                             "source": dol["source"], "mesa": mesa}
    if price.get("lastSpot"):
        references["lastSpot"] = price["lastSpot"]
    if spot.get("value") is not None and spot.get("source") and ref_date:
        references["commercialUsd"] = {"value": spot["value"], "observedAt": ref_date,
                                       "source": spot["source"]}
    ptax = read_market_reference("ptax")
    if not ptax:
        legacy = {}
        try:
            legacy = json.loads(VTC_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        if isinstance(legacy, dict) and legacy.get("fonteVtc") == "local" and legacy.get("ptax") is not None and legacy.get("ptaxHora"):
            ptax = {"value": legacy["ptax"], "observedAt": legacy["ptaxHora"],
                    "source": "BCB · PTAX abertura"}
    if (vtc or {}).get("ptaxHora") and vtc.get("ptax") is not None:
        current = {"value": vtc["ptax"], "observedAt": vtc["ptaxHora"], "source": "BCB · PTAX abertura"}
        if current["observedAt"] >= ptax.get("observedAt", ""):
            ptax = current
    if ptax:
        references["ptax"] = ptax
    try:
        reference_day = datetime.strptime(ref_date, "%d/%m/%Y").date()
    except (ValueError, TypeError):
        return references
    candle = next((row for row in reversed(chart.get("candles") or [])
                   if row.get("date") == reference_day.isoformat()
                   and row.get("symbol") == _simbolo_wdo_vigente(reference_day)), None)
    if candle:
        references["extremos"] = compute_extremos({"extremos": {
            "maximaAnterior": candle.get("high"), "minimaAnterior": candle.get("low"),
            "referencia": ref_date, "contrato": candle.get("symbol"), "fonte": candle.get("source"),
        }})
    return references


def fetch_ptax_abertura(dia):
    """Primeiro boletim PTAX do dia (abertura, ~10h) via BCB Olinda."""
    try:
        url = (
            "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
            "CotacaoMoedaDia(moeda=@moeda,dataCotacao=@dataCotacao)"
            f"?@moeda='USD'&@dataCotacao='{dia.strftime('%m-%d-%Y')}'&$format=json"
        )
        r = requests.get(url, timeout=15, headers=HEADERS)
        r.raise_for_status()
        boletins = r.json().get("value") or []
        for boletim in boletins:
            if boletim.get("tipoBoletim") == "Abertura":
                return {
                    "ptax": round(float(boletim["cotacaoVenda"]) * 1000, 1),
                    "hora": boletim.get("dataHoraCotacao"),
                }
    except Exception as e:
        print(f"[ptax-abertura] {e}", flush=True)
    return None


def ensure_previous_ptax(now):
    previous_day = ultimo_dia_util(now.date())
    saved = read_market_reference("ptax")
    if str(saved.get("observedAt") or "")[:10] >= previous_day.isoformat():
        return
    result = fetch_ptax_abertura(previous_day)
    if result and result.get("hora"):
        save_market_reference("ptax", {
            "value": result["ptax"], "observedAt": result["hora"],
            "source": "BCB · PTAX abertura",
        })


_PTAX_PARTIALS_CACHE = {"date": None, "fetched": 0.0, "items": []}


def fetch_ptax_partials(dia):
    """Retorna somente boletins publicados oficialmente pelo BCB para o dia."""
    cached = _PTAX_PARTIALS_CACHE
    if cached["date"] == dia.isoformat() and time.time() - cached["fetched"] < 300:
        return list(cached["items"])
    try:
        url = (
            "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
            "CotacaoMoedaDia(moeda=@moeda,dataCotacao=@dataCotacao)"
            f"?@moeda='USD'&@dataCotacao='{dia.strftime('%m-%d-%Y')}'&$format=json"
        )
        response = requests.get(url, timeout=15, headers=HEADERS)
        response.raise_for_status()
        rows = response.json().get("value") or []
        items = []
        for row in rows:
            try:
                items.append({
                    "tipo": str(row.get("tipoBoletim") or "PTAX"),
                    "hora": str(row.get("dataHoraCotacao") or ""),
                    "venda": round(float(row["cotacaoVenda"]) * 1000, 1),
                })
            except (KeyError, TypeError, ValueError):
                continue
        items.sort(key=lambda item: item["hora"])
        cached.update({"date": dia.isoformat(), "fetched": time.time(), "items": items})
        return list(items)
    except Exception as e:
        print(f"[ptax-parciais] {e}", flush=True)
        return list(cached["items"]) if cached["date"] == dia.isoformat() else []


def compute_vtc_levels(ptax, frp0, config):
    stress = float(config.get("vtcStress") or 10)
    delta_baixa = float(config.get("vtcDeltaBaixa") or 0.0045)
    delta_alta = float(config.get("vtcDeltaAlta") or 0.005)
    base = ptax + frp0
    base_stress = base + stress
    return {
        "base": round(base, 1),
        "levels": {
            "vtcResBaixa": round(base * (1 + delta_baixa), 1),
            "vtcResAlta": round(base_stress * (1 + delta_alta), 1),
            "vtcSupBaixa": round(base * (1 - delta_baixa), 1),
            "vtcSupAlta": round(base_stress * (1 - delta_alta), 1),
        },
    }


def update_vtc(price_estimated):
    """Build VTC from local official BCB PTAX and a trusted local price."""
    now = datetime.now(BRT)
    today = now.date()
    store = {}
    try:
        store = json.loads(VTC_FILE.read_text(encoding="utf-8"))
    except Exception:
        store = {}

    if not dia_util_b3(today):
        return {"status": "sem-pregao"}
    if now.time() < dtime(10, 15):
        return {"status": "aguardando", "fechaEm": "10:15 BRT"}

    config = load_config()
    manual = config.get("vtcFrp0Manual")
    stored_is_public = (
        store.get("fonteVtc") == "public-api"
        or str(store.get("frp0Fonte") or "").startswith("API p")
    )

    if (
        store.get("date") == today.isoformat()
        and store.get("levels")
        and not stored_is_public
    ):
        estimado_guardado = store.get("frp0Estimado")
        if manual not in (None, ""):
            frp0, fonte = float(manual), "manual"
        elif estimado_guardado is not None:
            frp0, fonte = float(estimado_guardado), "estimado"
        elif store.get("frp0Fonte") == "manual":
            return {"status": "aguardando-preco", "ptax": store.get("ptax")}
        elif store.get("frp0") is not None:
            frp0, fonte = float(store["frp0"]), store.get("frp0Fonte", "estimado")
        else:
            return {"status": "aguardando-preco", "ptax": store.get("ptax")}

        computed = compute_vtc_levels(store["ptax"], frp0, config)
        store.update({
            "frp0": round(frp0, 1),
            "frp0Fonte": fonte,
            "fonteVtc": "local",
            "fonteVtcDescricao": "PTAX oficial BCB + estimativa local",
            "base": computed["base"],
            "levels": computed["levels"],
            "ptaxParciais": fetch_ptax_partials(today),
        })
        try:
            VTC_FILE.write_text(json.dumps(store, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            print(f"[vtc] {e}", flush=True)
        return {**store, "status": "fechado"}

    ptax_info = fetch_ptax_abertura(today)
    if not ptax_info:
        return {"status": "aguardando-ptax"}

    ptax = float(ptax_info["ptax"])
    reference = {"value": ptax, "observedAt": ptax_info["hora"], "source": "BCB · PTAX abertura"}
    if reference != read_market_reference("ptax"):
        save_market_reference("ptax", reference)
    frp0_estimado = (
        round(float(price_estimated) - ptax, 1)
        if price_estimated is not None else None
    )
    if manual not in (None, ""):
        frp0, fonte = float(manual), "manual"
    elif frp0_estimado is not None:
        frp0, fonte = frp0_estimado, "estimado"
    else:
        return {"status": "aguardando-preco", "ptax": ptax}

    computed = compute_vtc_levels(ptax, frp0, config)
    store = {
        "date": today.isoformat(),
        "ptax": ptax,
        "ptaxHora": ptax_info["hora"],
        "frp0": round(frp0, 1),
        "frp0Estimado": frp0_estimado,
        "frp0Fonte": fonte,
        "fonteVtc": "local",
        "fonteVtcDescricao": "PTAX oficial BCB + estimativa local",
        "base": computed["base"],
        "levels": computed["levels"],
        "ptaxParciais": fetch_ptax_partials(today),
        "fechadoEm": now.strftime("%H:%M BRT"),
    }
    try:
        VTC_FILE.write_text(json.dumps(store, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print(f"[vtc] {e}", flush=True)
    return {**store, "status": "fechado"}


def all_levels(paridade, extremos, vtc):
    """Lista única de níveis com grupo, para confluência e alertas."""
    items = []
    if paridade:
        for key, name in LEVEL_NAMES.items():
            if paridade.get(key) is not None:
                items.append({"key": key, "name": name, "group": "paridade",
                              "value": paridade[key]})
    if extremos:
        for key, name, _off, _base in EXTREMO_DEFS:
            items.append({"key": key, "name": name, "group": "extremos",
                          "value": extremos["levels"][key]})
    if vtc and vtc.get("levels"):
        for key, name in VTC_DEFS:
            items.append({"key": key, "name": name, "group": "vtc",
                          "value": vtc["levels"][key]})
    for item in items:
        groups = {
            other["group"] for other in items
            if other["key"] != item["key"]
            and abs(other["value"] - item["value"]) <= CONFLUENCE_RANGE
        }
        item["confluenceGroups"] = sorted(groups - {item["group"]})
        item["confluence"] = len(groups | {item["group"]})
    return items


# ============================================================
# CONFIGURAÇÕES + ALERTAS WHATSAPP + REGISTRO DE TOQUES
# A URL da API fica só no servidor (env), nunca é exibida na tela.
# ============================================================
# Definida no .env do servidor (fora do Git). Sem ela, alertas WhatsApp ficam inativos.
WHATSAPP_API_URL = os.environ.get("WHATSAPP_API_URL", "")
CONFIG_FILE = DATA_DIR / "config.json"
ALERT_SENT_FILE = DATA_DIR / "alert_sent.json"
DEFAULT_CONFIG = {
    "whatsappDestination": os.environ.get("WHATSAPP_DESTINATION", ""),
    "whatsappApiUrl": "",
    "whatsappEnabled": True,
    "alertTouch": True,
    "alertApproach": True,
    "alertNews": True,
    "alertPreOpen": True,
    "approachDistance": 5,
    "vtcStress": 10,
    "vtcDeltaBaixa": 0.0045,
    "vtcDeltaAlta": 0.005,
    "vtcFrp0Manual": None,
    "manualParams": {"operacao": "", "values": {}},
    "levelAlerts": {"maxima": True, "abertura": True, "precoJusto": True, "minima": True},
}
LEVEL_NAMES = {
    "maxima": "Máxima (MaxDol)",
    "abertura": "Abertura (AberturaDol)",
    "precoJusto": "Preço Justo",
    "minima": "Mínima (MinDol)",
    "ext1Sup": "Extremo 1 superior", "ext1Inf": "Extremo 1 inferior",
    "ext2Sup": "Extremo 2 superior", "ext2Inf": "Extremo 2 inferior",
    "ext3Sup": "Extremo 3 superior", "ext3Inf": "Extremo 3 inferior",
    "vtcResBaixa": "VTC resistência baixa", "vtcResAlta": "VTC resistência alta",
    "vtcSupBaixa": "VTC suporte baixa", "vtcSupAlta": "VTC suporte alta",
}


def load_config():
    config = dict(DEFAULT_CONFIG)
    try:
        saved = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        for key in DEFAULT_CONFIG:
            if key in saved:
                config[key] = saved[key]
    except Exception:
        pass
    return config


def save_config(config):
    try:
        temp_file = CONFIG_FILE.with_name(CONFIG_FILE.name + ".tmp")
        temp_file.write_text(
            json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temp_file.replace(CONFIG_FILE)
        return True
    except Exception as e:
        print(f"[config] {e}", flush=True)
        return False


def brapi_key_configured():
    return bool(os.environ.get("BRAPI_API_KEY", "").strip() or
                ((DATA_DIR / "secrets" / "brapi_api_key").is_file() and
                 (DATA_DIR / "secrets" / "brapi_api_key").stat().st_size > 0))


def public_config(config):
    """Mask WhatsApp and BRAPI credentials in browser responses."""
    safe = dict(config)
    api_url = str(safe.pop("whatsappApiUrl", "") or "").strip() or WHATSAPP_API_URL
    destination = str(safe.pop("whatsappDestination", "") or "").strip()
    safe["whatsappApiUrl"] = ""
    safe["whatsappApiConfigured"] = bool(api_url)
    safe["whatsappDestination"] = ""
    safe["whatsappDestinationConfigured"] = bool(destination)
    safe["brapiApiKeyConfigured"] = brapi_key_configured()
    manual = safe.get("manualParams") or {"operacao": "", "values": {}}
    target = operacao_alvo(datetime.now(BRT)).isoformat()
    safe["manualParams"] = manual if manual.get("operacao") == target else {"operacao": target, "values": {}}
    return safe


def _alert_sent_load():
    try:
        return json.loads(ALERT_SENT_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _alert_sent_save(data):
    try:
        ALERT_SENT_FILE.write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        pass


def send_whatsapp(text, kind):
    """Envia alerta ao destino configurado. Retorna (ok, detalhe)."""
    config = load_config()
    toggle = {
        "touch": "alertTouch",
        "approach": "alertApproach",
        "news": "alertNews",
        "preopen": "alertPreOpen",
        "test": None,
    }.get(kind)
    if not config.get("whatsappEnabled"):
        return False, "WhatsApp desativado nas configurações"
    if toggle and not config.get(toggle):
        return False, f"alerta {kind} desativado"
    api_url = str(config.get("whatsappApiUrl") or "").strip() or WHATSAPP_API_URL
    if not api_url:
        return False, "API de WhatsApp não configurada"
    destination = str(config.get("whatsappDestination") or "").strip()
    if not destination:
        return False, "destino não configurado"
    number = destination if "@" in destination else "".join(
        ch for ch in destination if ch.isdigit()
    )
    try:
        r = requests.post(
            api_url,
            json={"number": number, "message": text},
            timeout=20, headers=HEADERS,
        )
        ok = r.status_code < 300
        detail = f"HTTP {r.status_code}"
        try:
            body = r.json()
            if isinstance(body, dict) and body.get("success") is False:
                ok = False
                detail = str(body.get("error") or detail)
        except Exception:
            pass
    except Exception as e:
        ok, detail = False, str(e)
    with LOCK:
        STATE["whatsappLast"] = {
            "ok": ok, "kind": kind, "detail": detail,
            "at": datetime.now(BRT).strftime("%d/%m/%Y %H:%M:%S BRT"),
        }
    print(f"[whatsapp] {kind} ok={ok} {detail}", flush=True)
    return ok, detail


def _db():
    conn = sqlite3.connect(DATA_DIR / "sischarral.db")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS touches ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, level TEXT, "
        "value REAL, price REAL, bias_score INTEGER, bias_label TEXT, "
        "pair_state TEXT, provisional INTEGER, "
        "out5 REAL, out15 REAL, out30 REAL)"
    )
    return conn


def record_touch(level, value, price, bias, provisional):
    try:
        conn = _db()
        conn.execute(
            "INSERT INTO touches (ts, level, value, price, bias_score, "
            "bias_label, pair_state, provisional) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                datetime.now(UTC).isoformat(), level, value, price,
                (bias or {}).get("score"), (bias or {}).get("label"),
                ((bias or {}).get("pairEuropeMxn") or {}).get("state"),
                1 if provisional else 0,
            ),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[touches] {e}", flush=True)


def update_touch_outcomes(price):
    if not price:
        return
    try:
        conn = _db()
        now = datetime.now(UTC)
        rows = conn.execute(
            "SELECT id, ts, price, out5, out15, out30 FROM touches "
            "WHERE out30 IS NULL ORDER BY id DESC LIMIT 50"
        ).fetchall()
        for tid, ts, touch_price, out5, out15, out30 in rows:
            elapsed = (now - datetime.fromisoformat(ts)).total_seconds() / 60
            diff = round(price - touch_price, 1)
            updates = {}
            if out5 is None and elapsed >= 5:
                updates["out5"] = diff
            if out15 is None and elapsed >= 15:
                updates["out15"] = diff
            if out30 is None and elapsed >= 30:
                updates["out30"] = diff
            for col, val in updates.items():
                conn.execute(
                    f"UPDATE touches SET {col} = ? WHERE id = ?", (val, tid)
                )
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[touches-outcome] {e}", flush=True)


def recent_touches():
    try:
        conn = _db()
        rows = conn.execute(
            "SELECT ts, level, value, price, bias_score, bias_label, "
            "provisional, out5, out15, out30 FROM touches "
            "ORDER BY id DESC LIMIT 20"
        ).fetchall()
        conn.close()
        return [
            {
                "time": datetime.fromisoformat(r[0]).astimezone(BRT).strftime("%d/%m %H:%M"),
                "level": r[1], "levelName": LEVEL_NAMES.get(r[1], r[1]),
                "value": r[2], "price": r[3], "biasScore": r[4],
                "biasLabel": r[5], "provisional": bool(r[6]),
                "out5": r[7], "out15": r[8], "out30": r[9],
            }
            for r in rows
        ]
    except Exception:
        return []


def context_verdict(level, bias):
    score = (bias or {}).get("score") or 0
    if level == "maxima":
        if score <= -25:
            return "a favor da reversão (viés vendido)"
        if score >= 25:
            return "contra a reversão — cautela, risco de rompimento"
    if level == "minima":
        if score >= 25:
            return "a favor da reversão (viés comprado)"
        if score <= -25:
            return "contra a reversão — cautela, risco de rompimento"
    return "contexto neutro do viés"


_SERVER_TOUCH = {}


def evaluate_level_alerts(price, levels, bias, items=None, confiavel=True):
    """Toques são avaliados no servidor e registrados mesmo sem navegador.
    Aproximação, áudio e voz são tratados pelo painel aberto."""
    if not price or not levels:
        return
    if not confiavel:
        # Preço estimado divergindo do futuro B3: sem alerta de
        # toque/aproximação (alerta errado é pior que nenhum).
        # Só atualiza a referência para não disparar na volta.
        for st in _SERVER_TOUCH.values():
            st["lastPrice"] = price
        return
    agora = datetime.now(BRT)
    if (not dia_util_b3(agora.date()) or levels.get("provisorio")
            or not (dtime(8, 55) <= agora.time() <= dtime(17, 30))):
        return
    config = load_config()
    approach = max(1, int(config.get("approachDistance") or 5))
    touch_messages = []
    now = time.time()
    if items is None:
        items = [
            {"key": k, "name": n, "group": "paridade",
             "value": levels.get(k), "confluence": 1, "confluenceGroups": []}
            for k, n in LEVEL_NAMES.items() if levels.get(k) is not None
        ]
    for item in items:
        key, name, value = item["key"], item["name"], item["value"]
        if value is None:
            continue
        level_alert_key = {
            "maxima": "maxima", "abertura": "abertura",
            "precoJusto": "precoJusto", "minima": "minima",
        }.get(key)
        if level_alert_key and not (config.get("levelAlerts") or {}).get(level_alert_key, True):
            st = _SERVER_TOUCH.setdefault(
                key, {"armed": True, "approachArmed": True, "last": 0,
                      "lastPrice": None, "initialized": True}
            )
            st["lastPrice"] = price
            st["armed"] = False
            continue
        # Política anti-ruído: paridade e extremos sempre alertam;
        # VTC só com confluência de outro grupo a até 7 pontos.
        alert_ok = item["group"] in ("paridade", "extremos") or (
            item["group"] == "vtc" and item.get("confluence", 1) >= 2
        )
        st = _SERVER_TOUCH.setdefault(
            key, {"armed": True, "approachArmed": True, "last": 0,
                  "lastPrice": None, "initialized": False}
        )
        dist = abs(price - value)
        if not st["initialized"]:
            # primeira leitura após subir: só estabelece a base, sem
            # disparar alerta pelo preço já estar no nível
            st["initialized"] = True
            st["armed"] = dist > 10
            st["approachArmed"] = dist > approach + 5
            st["lastPrice"] = price
            continue
        if dist > 15:
            st["armed"] = True
        if dist > approach + 5:
            st["approachArmed"] = True
        crossed = st["lastPrice"] is not None and (
            (st["lastPrice"] < value <= price)
            or (st["lastPrice"] > value >= price)
        )
        touching = dist <= 2 or crossed
        verdict = context_verdict(key, bias)
        if item.get("confluence", 1) >= 2:
            verdict += (
                f" · CONFLUÊNCIA com {', '.join(item['confluenceGroups'])}"
            )
        bias_txt = (
            f"Viés {(bias or {}).get('label', '—')} "
            f"({(bias or {}).get('score', 0):+d})"
        )
        prov = " (nível provisório)" if levels.get("provisorio") else ""
        if touching and alert_ok and st["armed"] and now - st["last"] > 1800:
            st["armed"] = False
            st["approachArmed"] = False
            st["last"] = now
            record_touch(key, value, price, bias, levels.get("provisorio"))
            touch_messages.append(f"📍 {name}: {value:.0f}")
        # Aproximação NÃO alerta (decisão do Rosano 07/12): só toque.
        st["lastPrice"] = price
    if touch_messages:
        send_whatsapp(
            "🔔 *CHARRAL* — tocou marcação\n"
            + "\n".join(touch_messages) + "\n"
            f"Preço agora: ~{price:.0f} · {bias_txt}\n"
            "👉 Só o toque. Entrada é pelo seu gatilho no Profit.",
            "touch",
        )


def maybe_news_alert(agenda):
    if not agenda or not agenda.get("alert"):
        return
    alert = agenda["alert"]
    if alert["level"] not in ("ambar", "vermelho"):
        return
    ev = alert["event"]
    key = f"news:{ev['title']}:{ev['timeUtc']}:{alert['level']}"
    sent = _alert_sent_load()
    if sent.get(key):
        return
    when = "em 15 min" if alert["level"] == "ambar" else "em 5 min"
    ok, _detail = send_whatsapp(
        f"⚠️ *CHARRAL* — notícia forte {when}\n"
        f"{ev['title']} às {ev['timeBrt']} BRT\n"
        "👉 Evite abrir ou aumentar posição agora.",
        "news",
    )
    if ok:
        sent[key] = datetime.now(UTC).isoformat(); _alert_sent_save(sent)


def build_preopen_summary(params, levels, bias, agenda):
    items = {i["key"]: i["value"] for i in (params or {}).get("items", [])}
    next_ev = (agenda or {}).get("nextTierA") or {}
    lines = [
        f"🌅 *CHARRAL* — pregão {(params or {}).get('diaOperacao', '—')}",
        f"Viés: {(bias or {}).get('label', '—')} ({(bias or {}).get('score', 0):+d}/100)",
    ]
    if levels:
        lines.append(
            f"📍 Máxima {levels.get('maxima'):.0f} · Preço Justo "
            f"{levels.get('precoJusto'):.0f} · Mínima {levels.get('minima'):.0f}")
    lines.append(
        f"Parâmetros: DOL {items.get('DOLAnterior', '—')} · "
        f"DXY {items.get('DXY0855', '—')}% · DI {(round(items['TaxaDI'],2) if isinstance(items.get('TaxaDI'),(int,float)) else items.get('TaxaDI','—'))} · "
        f"Comercial {items.get('USDComercial', '—')} · Dias {items.get('DiasDI', '—')}")
    if next_ev:
        lines.append(
            f"⚠️ Notícia forte: {next_ev.get('title')} "
            f"{next_ev.get('timeBrt')} BRT")
    return "\n".join(lines)


def maybe_preopen(params, levels, bias, agenda):
    now = datetime.now(BRT)
    if not dia_util_b3(now.date()) or now.time() < dtime(8, 56):
        return
    if not params or not params.get("dxyFinal"):
        return
    key = f"preopen:{now.date().isoformat()}"
    sent = _alert_sent_load()
    if sent.get(key):
        return
    text = build_preopen_summary(params, levels, bias, agenda)
    with LOCK:
        STATE["preOpen"] = {
            "date": now.strftime("%d/%m/%Y"),
            "at": now.strftime("%H:%M BRT"),
            "text": text,
        }
    ok, _detail = send_whatsapp(text, "preopen")
    if ok:
        sent[key] = datetime.now(UTC).isoformat(); _alert_sent_save(sent)


def score_history():
    try:
        conn = sqlite3.connect(DATA_DIR / "sischarral.db")
        rows = conn.execute(
            "SELECT ts, score FROM score_log ORDER BY ts DESC LIMIT 200"
        ).fetchall()
        conn.close()
        today = datetime.now(BRT).date()
        points = []
        for ts, score in reversed(rows):
            dt = datetime.fromisoformat(ts).astimezone(BRT)
            if dt.date() == today:
                points.append({"time": dt.strftime("%H:%M"), "score": score})
        return points
    except Exception:
        return []


# ============================================================
# AGENDA ECONÔMICA (Tier A, alerta T-15)
# ============================================================
TIER_A_KEYWORDS = [
    "fomc", "federal funds rate", "fed chair", "powell",
    "non-farm", "nonfarm", "payroll", "unemployment rate",
    "cpi", "consumer price", "pce", "ppi", "producer price",
    "retail sales", "ism manufacturing", "ism services",
    "advance gdp", "prelim gdp",
    "copom", "ipca", "selic", "focus", "gdp", "pib",
    "igp-m", "igpm", "ibc-br", "current account", "trade balance",
    "unemployment claims", "jobless claims", "durable goods",
    "consumer confidence", "michigan", "jolts", "adp",
    "fed ", "federal reserve", "treasury", "auction",
    "bcb", "central bank", "inflation expectations",
]
CALENDAR_URL = "https://biquote.io/api/calendar"


# Viés esperado do evento para o DÓLAR (compra = dólar sobe).
# Sem dado divulgado, quase tudo é "depende": a seta só vira
# compra/venda quando actual sai vs forecast, pela regra abaixo.
# EUA forte (CPI/payroll/PIB/vendas acima) -> juros/DXY sobem ->
# compra dólar. Desemprego EUA acima -> vende. Brasil: IPCA/Selic
# acima -> carry/juro real sobe -> vende dólar; atividade BRL
# forte -> vende; fraca -> compra. Fala de banco central: depende
# do tom, nunca inventar.
_INVERSO_USD = ("unemployment", "jobless claims", "initial claims")
_FALA = ("speech", "speaks", "press conference", "testif", "statement",
         "minutes", "ata ", "relatório", "report")

def _num(v):
    try:
        return float(str(v).replace("%", "").replace("K", "e3")
                     .replace("M", "e6").replace(",", ".").strip())
    except Exception:
        return None

def vies_evento(title, country, forecast, actual):
    t = title.lower()
    if any(k in t for k in _FALA) or "copom" in t or "fomc" in t \
            or "federal funds" in t or "selic" in t:
        return {"vies": "depende", "icone": "◆", "cor": "ambar",
                "rotulo": "depende do tom/decisão",
                "regra": "hawkish (juros altos por mais tempo) tende a "
                         + ("comprar dólar" if country == "USD"
                            else "vender dólar (carry)")}
    f, a = _num(forecast), _num(actual)
    # direção se vier ACIMA do forecast
    if country == "USD":
        acima_compra = not any(k in t for k in _INVERSO_USD)
    else:  # BRL: inflação/atividade forte valoriza o real
        acima_compra = False
    regra = ("acima do forecast tende a comprar dólar; abaixo, vender"
             if acima_compra else
             "acima do forecast tende a vender dólar; abaixo, comprar")
    if f is None or a is None or a == f:
        return {"vies": "depende", "icone": "◆", "cor": "ambar",
                "rotulo": "depende do dado", "regra": regra}
    compra = (a > f) == acima_compra
    return {"vies": "compra" if compra else "venda",
            "icone": "▲" if compra else "▼",
            "cor": "verde" if compra else "vermelho",
            "rotulo": "viés comprador de dólar" if compra
                      else "viés vendedor de dólar",
            "regra": f"saiu {actual} vs forecast {forecast} — " + regra}

def fetch_juros_brasil():
    """Selic meta (SGS 432), CDI anualizado (SGS 12) e Focus
    (Olinda): Selic próxima reunião + IPCA/Câmbio ano corrente.
    Fonte pública BCB sem chave; falha vira campo vazio rotulado."""
    out = {"fonte": "BCB SGS + Focus (Olinda)", "ok": False}
    hoje = datetime.now(BRT).date()
    inicio = (hoje - timedelta(days=120)).strftime("%d/%m/%Y")
    fim = hoje.strftime("%d/%m/%Y")

    def _last_sgs(series):
        r = requests.get(
            f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{series}/dados",
            params={"formato": "json", "dataInicial": inicio, "dataFinal": fim},
            timeout=15, headers=HEADERS,
        )
        r.raise_for_status()
        rows = []
        for item in r.json():
            try:
                day = datetime.strptime(item["data"], "%d/%m/%Y").date()
                value = float(item["valor"])
            except (KeyError, TypeError, ValueError):
                continue
            if day <= hoje:
                rows.append((day, value))
        return max(rows, key=lambda row: row[0]) if rows else None

    try:
        latest = _last_sgs(432)
        if latest:
            out["selicMeta"] = latest[1]
            out["selicData"] = latest[0].strftime("%d/%m/%Y")
    except Exception as e:
        out["erroSelic"] = str(e)[:100]
    try:
        latest = _last_sgs(12)
        if latest:
            diaria = latest[1] / 100
            out["cdiAnual"] = round(((1 + diaria) ** 252 - 1) * 100, 3)
            out["cdiData"] = latest[0].strftime("%d/%m/%Y")
    except Exception as e:
        out["erroCdi"] = str(e)[:100]
    try:
        base = ("https://olinda.bcb.gov.br/olinda/servico/Expectativas/"
                "versao/v1/odata/")
        # Olinda não aceita espaço como "+" (requests params): URL manual
        r = requests.get(base + "ExpectativasMercadoSelic?"
                         "$filter=baseCalculo%20eq%200&$orderby=Data%20desc"
                         "&$top=30&$format=json",
                         timeout=20, headers=HEADERS)
        vals = r.json().get("value") or []
        if vals:
            ultima = vals[0]["Data"]
            reunioes = [v for v in vals if v["Data"] == ultima]
            def _ord_reuniao(v):
                try:
                    n, ano_r = (v.get("Reuniao") or "R9/9999")[1:].split("/")
                    return (int(ano_r), int(n))
                except Exception:
                    return (9999, 9)
            reunioes = [v for v in reunioes
                        if _ord_reuniao(v)[0] >= datetime.now(BRT).year]
            reunioes.sort(key=_ord_reuniao)
            out["focusData"] = ultima
            out["focusSelicProxima"] = {
                "reuniao": reunioes[0].get("Reuniao"),
                "mediana": reunioes[0].get("Mediana")}
        ano = str(datetime.now(BRT).year)
        for ind, chave in (("IPCA", "focusIpca"), ("Câmbio", "focusCambio")):
            from urllib.parse import quote
            filtro = quote(f"Indicador eq '{ind}' and baseCalculo eq 0 "
                           f"and DataReferencia eq '{ano}'")
            r = requests.get(base + "ExpectativasMercadoAnuais?"
                             f"$filter={filtro}&$orderby=Data%20desc"
                             "&$top=1&$format=json",
                             timeout=20, headers=HEADERS)
            vals = r.json().get("value") or []
            if vals:
                out[chave] = {"mediana": vals[0].get("Mediana"),
                              "ano": ano, "data": vals[0].get("Data")}
    except Exception as e:
        out["erroFocus"] = str(e)[:100]
    out["ok"] = "selicMeta" in out
    out["leitura"] = ("Juro Brasil alto/subindo = carry a favor do real "
                      "(pressão vendedora no dólar); queda de Selic "
                      "esperada reduz esse suporte.")
    return out


def fetch_juros_eua():
    """Curva diária oficial de Treasury dos EUA (2Y/5Y/10Y), XML público."""
    url = "https://www.treas.gov/sites/default/files/interest-rates/yield.xml"
    out = {
        "ok": False,
        "fonte": "U.S. Treasury — Daily Treasury Par Yield Curve",
        "sourceUrl": url,
    }
    try:
        r = requests.get(url, timeout=15, headers=HEADERS)
        r.raise_for_status()
        root = ET.fromstring(r.content)
        rows = []
        for node in root.findall(".//G_NEW_DATE"):
            raw_date = node.findtext("NEW_DATE")
            if not raw_date:
                continue
            try:
                day = datetime.strptime(raw_date, "%m-%d-%Y").date()
                two = float(node.findtext(".//BC_2YEAR"))
                five = float(node.findtext(".//BC_5YEAR"))
                ten = float(node.findtext(".//BC_10YEAR"))
            except (TypeError, ValueError):
                continue
            if all(0 < value < 30 for value in (two, five, ten)):
                rows.append((day, two, five, ten))
        if not rows:
            raise ValueError("Treasury XML sem curva 2Y/5Y/10Y válida")
        day, two, five, ten = max(rows, key=lambda row: row[0])
        out.update({
            "ok": True,
            "data": day.strftime("%d/%m/%Y"),
            "twoYear": two,
            "fiveYear": five,
            "tenYear": ten,
            "atualizadoEm": datetime.now(BRT).strftime("%d/%m/%Y %H:%M BRT"),
            "nota": "Taxas par Treasury de fechamento diário; não são a meta Fed Funds.",
        })
    except Exception as e:
        out["erro"] = str(e)[:160]
        print(f"[juros-eua] Treasury XML indisponível: {e}", flush=True)
    return out


def fetch_calendar():
    events = []
    verified = False
    try:
        agora = datetime.now(UTC)
        params = {
            "from": (agora - timedelta(days=1)).isoformat().replace("+00:00", "Z"),
            "to": (agora + timedelta(days=7)).isoformat().replace("+00:00", "Z"),
        }
        r = requests.get(CALENDAR_URL, params=params, timeout=20, headers=HEADERS)
        r.raise_for_status()
        raw = r.json()
        if not isinstance(raw, list):
            raise ValueError("Biquote calendar returned a non-list payload")
        verified = True
        for ev in raw:
            country = (ev.get("currency") or ev.get("country") or "").upper()
            if country not in ("USD", "BRL"):
                continue
            impact = (ev.get("importance") or ev.get("impact") or "").strip().lower()
            title = ev.get("name") or ev.get("title") or ""
            if not title:
                continue
            if any(word in title.lower() for word in (
                "economic projections", "fomc statement", "y/y",
            )):
                continue
            is_tier_a = impact == "high" and any(
                key in title.lower() for key in TIER_A_KEYWORDS
            )
            relevant = any(key in title.lower() for key in TIER_A_KEYWORDS)
            if impact not in ("high", "medium"):
                continue
            if impact == "medium" and not relevant:
                continue
            time_raw = ev.get("time") or ev.get("date")
            if not time_raw:
                continue
            raw_text = str(time_raw)
            date_only = len(raw_text) == 10 and raw_text[4:5] == "-"
            try:
                if date_only:
                    event_day = date.fromisoformat(raw_text)
                    dt = datetime.combine(event_day, dtime(23, 59), BRT)
                    time_mode = "date"
                    time_brt = f"{event_day:%d/%m}  · horário não divulgado"
                else:
                    dt = datetime.fromisoformat(raw_text.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=UTC)
                    time_mode = (ev.get("timeMode") or "exact").lower()
                    time_brt = dt.astimezone(BRT).strftime("%d/%m %H:%M")
            except (TypeError, ValueError):
                continue
            events.append({
                "title": title,
                "country": country,
                "impact": "ALTO" if impact == "high" else "MÉDIO",
                "estrelas": 3 if is_tier_a else 2 if impact == "high" else 1,
                **vies_evento(title, country, ev.get("forecast"), ev.get("actual")),
                "tierA": bool(is_tier_a and time_mode == "exact"),
                "timeMode": time_mode,
                "source": ev.get("source") or "Biquote calendário econômico",
                "sourceUrl": ev.get("url") if str(ev.get("url") or "").startswith("https://") else None,
                "timeUtc": dt.astimezone(UTC).isoformat(),
                "timeBrt": time_brt,
                "forecast": ev.get("forecast") if ev.get("forecast") is not None else "?",
                "previous": ev.get("previous") if ev.get("previous") is not None else "?",
                "actual": ev.get("actual") if ev.get("actual") is not None else "Aguardando",
            })
    except Exception as e:
        print(f"[calendar] erro Biquote: {e}", flush=True)

    # Agenda BRL: calend?rio p?blico com datas e URLs das fontes oficiais
    # (BCB/IBGE/ANBIMA/B3). Complementa o feed Biquote, que pode retornar
    # apenas eventos USD na janela consultada.
    try:
        r = requests.get(
            "https://mesadodolar.com.br/api/v1/agenda",
            params={"limite": 100}, timeout=20, headers=HEADERS,
        )
        r.raise_for_status()
        payload = r.json()
        mesa_events = (payload.get("dados") or {}).get("eventos") or []
        today = datetime.now(BRT).date()
        existing = {
            (e["country"], e["title"].strip().casefold(), e["timeBrt"][:5])
            for e in events
        }
        for ev in mesa_events:
            if (ev.get("pais") or "").strip().casefold() != "brasil":
                continue
            try:
                event_day = date.fromisoformat(str(ev.get("data")))
            except (TypeError, ValueError):
                continue
            if event_day < today - timedelta(days=1) or event_day > today + timedelta(days=7):
                continue
            title = (ev.get("evento") or "").strip()
            if not title:
                continue
            tipo = str(ev.get("tipo") or "").strip().lower()
            if tipo in ("ipca", "copom"):
                impact, stars = "ALTO", 3
            elif tipo in ("focus", "fluxo", "ptax-mes", "leilao", "vencimento-dol", "vencimento-swap"):
                impact, stars = "MÉDIO", 2
            else:
                impact, stars = "MÉDIO", 1
            hora = str(ev.get("hora") or "").strip()
            if hora:
                try:
                    hh, mm = (int(part) for part in hora.split(":", 1))
                    dt = datetime.combine(event_day, dtime(hh, mm), BRT)
                    time_mode = "exact"
                    time_brt = dt.strftime("%d/%m %H:%M")
                except (TypeError, ValueError):
                    dt = datetime.combine(event_day, dtime(23, 59), BRT)
                    time_mode = "date"
                    time_brt = f"{event_day:%d/%m}  · horário não divulgado"
            else:
                dt = datetime.combine(event_day, dtime(23, 59), BRT)
                time_mode = "date"
                time_brt = f"{event_day:%d/%m}  · horário não divulgado"
            key = ("BRL", title.casefold(), time_brt[:5])
            if key in existing:
                continue
            source_url = ev.get("url") if str(ev.get("url") or "").startswith("https://") else None
            events.append({
                "title": title,
                "country": "BRL",
                "impact": impact,
                "estrelas": stars,
                **vies_evento(title, "BRL", None, None),
                "tierA": bool(stars == 3 and time_mode == "exact"),
                "timeMode": time_mode,
                "source": ev.get("fonte") or "Calendário oficial Brasil (Mesa do Dólar)",
                "sourceUrl": source_url,
                "sourceChecked": ev.get("conferido_em"),
                "description": ev.get("por_que_importa") or "Evento econômico brasileiro monitorado.",
                "timeUtc": dt.astimezone(UTC).isoformat(),
                "timeBrt": time_brt,
                "forecast": "?",
                "previous": "?",
                "actual": "Aguardando",
            })
            existing.add(key)
        verified = True
    except Exception as e:
        print(f"[calendar] complemento Brasil indisponível: {e}", flush=True)

    seen=set(); dedup=[]
    for e in events:
        k=(str(e.get("title","")).strip().lower(), e.get("timeUtc"))
        if k in seen: continue
        seen.add(k); dedup.append(e)
    events=dedup
    events.sort(key=lambda event: event["timeUtc"])
    return events, verified


# ============================================================
# Backtest novembro/2026: parâmetros históricos de um pregão
# Fontes públicas: brapi (WDOZ26 ajuste/máx/mín), Yahoo
# (BRL=X fechamento e DXY 08:50) e BCB SGS 12 (TaxaDI).
# ============================================================
_BACKTEST_CACHE = {}


def _yahoo_chart_data(symbol, inicio, fim, intervalo):
    from urllib.parse import quote
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{quote(symbol, safe='')}?period1={int(inicio.timestamp())}"
        f"&period2={int(fim.timestamp())}&interval={intervalo}"
        f"&includePrePost=false"
    )
    r = requests.get(url, timeout=20, headers=HEADERS)
    r.raise_for_status()
    result = (r.json().get("chart") or {}).get("result") or []
    return result[0] if result else {}


def _yahoo_chart(symbol, inicio, fim, intervalo):
    dados = _yahoo_chart_data(symbol, inicio, fim, intervalo)
    quote_dados = (dados.get("indicators") or {}).get("quote") or [{}]
    closes = quote_dados[0].get("close") or []
    return [
        (datetime.fromtimestamp(ts, BRT), close)
        for ts, close in zip(dados.get("timestamp") or [], closes)
        if close is not None
    ]


def parametros_historicos_novembro(dia):
    """Parâmetros do Charral para um pregão de novembro/2026."""
    if dia in _BACKTEST_CACHE:
        return _BACKTEST_CACHE[dia]
    operacao = date(2026, 11, dia)
    if not dia_util_b3(operacao):
        return {"ok": False, "erro": f"{operacao:%d/%m/%Y} não é dia útil B3"}
    referencia = ultimo_dia_util(operacao)
    erros = []
    fontes = {}

    # WDOZ26 fornece somente extremos do mini; nunca DOLAnterior.
    dol = maxima_ant = minima_ant = None
    try:
        r = requests.get(
            "https://brapi.dev/api/v2/futures/historical",
            params={
                "symbol": "WDOZ26",
                "startDate": (referencia - timedelta(days=10)).isoformat(),
                "endDate": referencia.isoformat(),
            },
            timeout=20, headers=HEADERS,
        )
        r.raise_for_status()
        historico = ((r.json().get("future") or {}).get("history")) or []
        for item in historico:
            item_data = datetime.fromtimestamp(item["date"], UTC).date()
            if item_data == referencia:
                maxima_ant = float(item["high"]) if item.get("high") else None
                minima_ant = float(item["low"]) if item.get("low") else None
                fontes["extremos"] = "brapi WDOZ26 · máxima/mínima do mini"
                break
    except Exception as e:
        erros.append(f"WDOZ26: {e}")
    if dol is None:
        fontes["DOLAnterior"] = "indisponível: histórico público gratuito do DOL cheio não validado; ajuste WDO não substitui DOL"
        erros.append("DOLAnterior indisponível: WDO/ajuste não substitui fechamento do DOL cheio")
    if maxima_ant is None or minima_ant is None:
        erros.append("extremos do dia anterior não encontrados")

    # USDComercial: candle spot M5 exato 16:55–17:00 BRT,
    # com cross-check Yahoo da mesma vela. PTAX/fechamento diário não substituem.
    comercial, fonte_comercial = buscar_comercial_fechamento(referencia)
    if comercial is not None:
        fontes["USDComercial"] = fonte_comercial
    else:
        erros.append("USDComercial M5 16:55–17:00 não validado")

    # TaxaDI: CDI diário BCB SGS 12 até o pregão anterior.
    taxa = None
    try:
        r = requests.get(
            "https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados",
            params={
                "formato": "json",
                "dataInicial": (referencia - timedelta(days=15)).strftime("%d/%m/%Y"),
                "dataFinal": referencia.strftime("%d/%m/%Y"),
            },
            timeout=20, headers=HEADERS,
        )
        r.raise_for_status()
        dados = r.json()
        if dados:
            diaria = float(dados[-1]["valor"]) / 100
            taxa = round(((1 + diaria) ** 252 - 1) * 100, 3)
            fontes["TaxaDI"] = f"BCB SGS 12 (CDI) · {dados[-1]['data']}"
    except Exception as e:
        erros.append(f"TaxaDI: {e}")
    if taxa is None:
        erros.append("TaxaDI não encontrada")

    # DXY0855: vela 5m 08:50–08:55 do dia vs fechamento anterior.
    dxy = None
    try:
        diarios = _yahoo_chart(
            "DX-Y.NYB",
            datetime.combine(operacao - timedelta(days=10), dtime(0), BRT),
            datetime.combine(operacao + timedelta(days=1), dtime(0), BRT),
            "1d",
        )
        anteriores = [c for ts, c in diarios if ts.date() < operacao]
        intraday = _yahoo_chart(
            "DX-Y.NYB",
            datetime.combine(operacao - timedelta(days=2), dtime(0), BRT),
            datetime.combine(operacao, dtime(9, 30), BRT),
            "5m",
        )
        limite = datetime.combine(operacao, dtime(8, 50), BRT)
        exatas = [(ts, c) for ts, c in intraday if ts == limite]
        if anteriores and exatas:
            ts_vela, close_vela = exatas[0]
            dxy = round((close_vela / anteriores[-1] - 1) * 100, 2)
            fontes["DXY0855"] = "Yahoo DX-Y.NYB · vela exata 08:50–08:55 BRT"
    except Exception as e:
        erros.append(f"DXY: {e}")
    if dxy is None:
        erros.append("DXY0855 não encontrado")

    # Dias úteis restantes no mês após o pregão (a fórmula geral
    # zera no primeiro pregão do mês, cuja base é do mês anterior).
    dias_di = sum(
        1 for d in range(operacao.day + 1, 31)
        if _valid_day(operacao.year, operacao.month, d)
        and dia_util_b3(date(operacao.year, operacao.month, d))
    )
    parametros = {
        "DOLAnterior": dol,
        "DXY0855": dxy,
        "TaxaDI": taxa,
        "USDComercial": comercial,
        "DiasDI": dias_di,
    }
    niveis = None
    if all(v is not None for v in parametros.values()):
        niveis = compute_levels({
            "dxyFinal": True,
            "items": [{"key": k, "value": v} for k, v in parametros.items()],
        })
    extremos = None
    if maxima_ant is not None and minima_ant is not None:
        extremos = {
            "maximaAnterior": maxima_ant,
            "minimaAnterior": minima_ant,
            "niveis": {
                "extremo1Superior": round(maxima_ant - 7.0, 1),
                "extremo1Inferior": round(minima_ant + 7.0, 1),
                "extremo2Superior": round(maxima_ant + 11.0, 1),
                "extremo2Inferior": round(minima_ant - 11.0, 1),
                "extremo3Superior": round(maxima_ant + 14.5, 1),
                "extremo3Inferior": round(minima_ant - 14.5, 1),
            },
        }
    resultado = {
        "ok": not erros,
        "servico": "Charral - parametros historicos novembro/2026",
        "contrato": "WDOZ26 (somente extremos; DOL cheio indisponível)",
        "diaOperacao": operacao.strftime("%d/%m/%Y"),
        "operacaoIso": operacao.isoformat(),
        "dia": operacao.day, "mes": operacao.month, "ano": operacao.year,
        "referencia": referencia.strftime("%d/%m/%Y"),
        "parametros": parametros,
        "extremos": extremos,
        "niveis": niveis,
        "fontes": fontes,
        "erros": erros,
    }
    if resultado["ok"]:
        _BACKTEST_CACHE[dia] = resultado
    return resultado


def agenda_state(events, verified, now_brt):
    now_utc = datetime.now(UTC)
    upcoming = []
    for ev in events:
        try:
            dt = datetime.fromisoformat(ev["timeUtc"])
        except (KeyError, TypeError, ValueError):
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        item = dict(ev)
        if item.get("timeMode") == "date":
            event_day = dt.astimezone(BRT).date()
            if now_brt.date() - timedelta(days=1) <= event_day <= now_brt.date() + timedelta(days=7):
                item["minutesTo"] = None
                upcoming.append(item)
            continue
        minutes = (dt - now_utc).total_seconds() / 60
        if minutes >= -45:
            item["minutesTo"] = round(minutes)
            upcoming.append(item)

    next_tier_a = next(
        (e for e in upcoming if e["tierA"] and e.get("minutesTo") is not None
         and e["minutesTo"] >= -5), None
    )
    alert = None
    if next_tier_a:
        m = next_tier_a["minutesTo"]
        if -5 <= m < 0:
            alert = {"level": "pos", "event": next_tier_a,
                     "text": "Janela de volatilidade — viés suspenso"}
        elif m <= 5:
            alert = {"level": "vermelho", "event": next_tier_a,
                     "text": "Evento iminente — viés congelado"}
        elif m <= 15:
            alert = {"level": "ambar", "event": next_tier_a,
                     "text": "Revisar stop, evitar abrir/aumentar posi??o"}

    ptax_caution = (
        now_brt.weekday() < 5
        and dtime(10, 0) <= now_brt.time() <= dtime(13, 15)
    )
    hoje = now_brt.date()
    do_dia = []
    for event in upcoming:
        try:
            event_day = datetime.fromisoformat(event["timeUtc"]).astimezone(BRT).date()
        except (TypeError, ValueError):
            continue
        if event_day == hoje:
            do_dia.append(event)
    tier_dia = [event for event in do_dia if event["tierA"]]
    if tier_dia:
        base = (f"Base do dia: {len(tier_dia)} evento(s) 3 estrelas hoje; "
                f"primeiro {tier_dia[0]['timeBrt']} "
                f"{tier_dia[0]['title']} ({tier_dia[0]['country']}) ? "
                f"{tier_dia[0].get('rotulo', 'depende')}. "
                "Janela de volatilidade perto do horário; viés do painel fica suspenso no alerta.")
    elif do_dia:
        base = (f"Base do dia: sem evento 3 estrelas com horário exato restante; "
                f"{len(do_dia)} evento(s) relevante(s) de Brasil/EUA na agenda.")
    else:
        base = "Base do dia: nenhum evento relevante restante hoje."

    upcoming.sort(key=lambda event: event.get("timeUtc") or "")
    return {
        "verified": verified,
        "baseDoDia": base,
        "eventosHoje": do_dia[:16],
        "events": upcoming[:20],
        "nextTierA": next_tier_a,
        "alert": alert,
        "ptaxCaution": ptax_caution,
    }


# ============================================================
# ESTADO GLOBAL + COLETORES
# ============================================================
STATE = {
    "bias": None,
    "chart": None,
    "wdoDaily": None,
    "params": None,
    "agenda": None,
    "levels": None,
    "price": None,
    "preOpen": None,
    "extremos": None,
    "vtc": None,
    "levelsAll": [],
    "whatsappLast": None,
    "updatedAt": None,
    "quotesError": None,
}
BCB_FLAG = {"active": False, "since": None}
LOCK = threading.Lock()
_last_score_log = 0.0


def log_score(bias, collector_at=None):
    global _last_score_log
    now = time.time()
    if now - _last_score_log < 300 or bias is None:
        return
    _last_score_log = now
    conn = None
    try:
        conn = sqlite3.connect(DATA_DIR / "sischarral.db")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS score_log ("
            "ts TEXT, score INTEGER, label TEXT, concordance INTEGER, fresh_pct INTEGER)"
        )
        captured_at = datetime.now(UTC).isoformat()
        conn.execute(
            "INSERT INTO score_log VALUES (?, ?, ?, ?, ?)",
            (captured_at, bias["score"], bias["label"],
             bias["concordance"], bias["freshPct"]),
        )

        # Shadow dataset: persist the full cross-market feature vector every 5 min.
        # This is deliberately separate from score_log to preserve the old schema.
        local_now = (
            datetime.strptime(collector_at, "%d/%m/%Y %H:%M:%S BRT").replace(tzinfo=BRT)
            if collector_at else datetime.now(BRT)
        )
        if local_now.weekday() < 5 and dtime(8, 0) <= local_now.time() <= dtime(18, 30):
            with LOCK:
                price = dict(STATE.get("price") or {})
                quotes_error = STATE.get("quotesError")
            mesa = price.get("mesa") or {}
            macro = bias.get("macroAlert") or {}
            signals = [
                {key: row.get(key) for key in (
                    "group", "name", "ticker", "weight", "direction", "kind",
                    "price", "change", "change60", "contribution", "ageMin",
                    "stale", "active", "effWeight",
                )}
                for row in bias.get("signals", [])
            ]
            conn.execute(
                "CREATE TABLE IF NOT EXISTS macro_signal_log ("
                "ts TEXT PRIMARY KEY, collector_at TEXT, score INTEGER, pair_score INTEGER, "
                "concordance INTEGER, fresh_pct INTEGER, macro_active INTEGER, "
                "macro_direction TEXT, macro_reason TEXT, confirmations_json TEXT, "
                "signals_json TEXT NOT NULL, bcb_flag INTEGER, price_reliable INTEGER, "
                "spot REAL, spot_timestamp TEXT, spot_age_seconds REAL, estimated_wdo REAL, "
                "mesa_stale INTEGER, quotes_error TEXT, schema_version INTEGER NOT NULL)"
            )
            conn.execute(
                "INSERT OR REPLACE INTO macro_signal_log VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    captured_at, collector_at or local_now.strftime("%d/%m/%Y %H:%M:%S BRT"),
                    bias.get("score"), (bias.get("pairEuropeMxn") or {}).get("score"),
                    bias.get("concordance"), bias.get("freshPct"),
                    1 if macro.get("active") else 0, macro.get("direction"),
                    macro.get("blockedReason"),
                    json.dumps(macro.get("confirmations") or [], ensure_ascii=False),
                    json.dumps(signals, ensure_ascii=False, separators=(",", ":")),
                    1 if BCB_FLAG.get("active") else 0,
                    1 if price.get("confiavel") is True else 0,
                    price.get("spot"), price.get("spotTimestamp"),
                    price.get("spotAgeSeconds"), price.get("estimadoWdo"),
                    1 if mesa.get("stale") is True else 0,
                    quotes_error, 2,
                ),
            )
        conn.commit()
    except Exception as e:
        if conn:
            conn.rollback()
        print(f"[db] {e}", flush=True)
    finally:
        if conn:
            conn.close()


def collector_loop():
    saved = {}
    for ticker, row in read_market_reference("quotes").items():
        try:
            saved[ticker] = {**row, "ts": datetime.fromisoformat(row["ts"]).astimezone(UTC)}
        except (TypeError, ValueError, KeyError):
            continue
    while True:
        try:
            fetched = fetch_quotes()
            quotes = merge_market_quotes(saved, fetched)
            records = {
                ticker: {key: row.get(key) for key in ("price", "prev", "hour_ago")}
                | {"ts": row["ts"]}
                for ticker, row in quotes.items()
            }
            if records != saved:
                saved = records
                save_market_reference("quotes", {
                    ticker: {**row, "ts": row["ts"].isoformat()} for ticker, row in records.items()
                })
            if quotes:
                now_brt = datetime.now(BRT)
                bias = compute_bias(quotes, now_brt, BCB_FLAG["active"])
                log_score(bias, now_brt.strftime("%d/%m/%Y %H:%M:%S BRT"))
                with LOCK:
                    STATE["bias"] = bias
                    STATE["updatedAt"] = now_brt.strftime("%d/%m/%Y %H:%M:%S BRT")
                    STATE["quotesError"] = None if fetched else "sem cotações novas"
            else:
                with LOCK:
                    STATE["quotesError"] = "sem cotações no momento"
        except Exception as e:
            print(f"[collector] {e}", flush=True)
            with LOCK:
                STATE["quotesError"] = str(e)
        time.sleep(25)


def wdo_daily_loop():
    while True:
        try:
            snapshot = fetch_wdo_chart()
            with LOCK:
                STATE["wdoDaily"] = snapshot
        except Exception as exc:
            print(f"[chart] coleta diária WDO: {type(exc).__name__}: {exc}", flush=True)
        now = datetime.now(BRT)
        if not dia_util_b3(now.date()):
            next_day = now.date() + timedelta(days=1)
            while not dia_util_b3(next_day):
                next_day += timedelta(days=1)
            seconds = (datetime.combine(next_day, dtime(20), BRT) - now).total_seconds()
        elif now.time() < dtime(20):
            seconds = min(900, (datetime.combine(now.date(), dtime(20), BRT) - now).total_seconds())
        elif now.time() < dtime(22):
            seconds = 1800  # tenta 20h, 20h30, 21h e 21h30; depois espera
        else:
            next_day = now.date() + timedelta(days=1)
            while not dia_util_b3(next_day):
                next_day += timedelta(days=1)
            seconds = (datetime.combine(next_day, dtime(20), BRT) - now).total_seconds()
        time.sleep(max(60, seconds))


# Intervalo do loop de parâmetros. Depois das 08:55 BRT, enquanto o
# DXY0855 do dia não fechar, cada volta tenta coletar a vela exata
# 08:50–08:55 no Yahoo — ou seja, retry a cada 30s (pedido do Rosano
# em 09/12/2026: no máximo 1 min entre tentativas) até capturar.
PARAMS_LOOP_SECONDS = 30


def params_loop():
    while True:
        try:
            params = atualizar_params_agendados()
            with LOCK:
                STATE["params"] = params
        except Exception as e:
            print(f"[params] {e}", flush=True)
        time.sleep(PARAMS_LOOP_SECONDS)


def calendar_loop():
    events, verified = [], False
    last_fetch = 0.0
    juros_br, juros_eua, last_juros = None, None, 0.0
    while True:
        try:
            if time.time() - last_fetch > 3600:
                events, verified = fetch_calendar()
                last_fetch = time.time()
            if time.time() - last_juros > 3600:
                juros_br = fetch_juros_brasil()
                juros_eua = fetch_juros_eua()
                last_juros = time.time()
            agenda_now = agenda_state(events, verified, datetime.now(BRT))
            agenda_now["jurosBrasil"] = juros_br
            agenda_now["jurosEua"] = juros_eua
            with LOCK:
                STATE["agenda"] = agenda_now
            maybe_news_alert(agenda_now)
        except Exception as e:
            print(f"[calendar-loop] {e}", flush=True)
        time.sleep(60)


# ============================================================
# SERVIDOR HTTP (stdlib)
# ============================================================

ADMIN_USER = os.environ.get("CHARRAL_ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("CHARRAL_ADMIN_PASSWORD", "")


def _admin_authorized(handler):
    """Painel é público; só a aba de configurações exige login admin."""
    if not ADMIN_PASSWORD:
        return False
    header = handler.headers.get("Authorization", "")
    if not header.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(header[6:]).decode("utf-8")
        user, _, password = decoded.partition(":")
    except Exception:
        return False
    return hmac.compare_digest(user, ADMIN_USER) and hmac.compare_digest(
        password, ADMIN_PASSWORD
    )


def _require_admin(handler):
    if _admin_authorized(handler):
        return True
    body = json.dumps(
        {"ok": False, "error": "Login de administrador necessário"}
    ).encode("utf-8")
    handler.send_response(401)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)
    return False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        from urllib.parse import urlparse
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            index = STATIC_DIR / "index.html"
            if index.exists():
                body = index.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            else:
                self._json({"error": "index.html ausente"}, 500)
        elif path in ("/manifest.json", "/icon.svg", "/favicon.ico", "/lightweight-charts.js", "/charral-central-operacoes.js", "/charral-reference-skin.css", "/TRADINGVIEW-NOTICE.txt"):
            name = "icon.svg" if path == "/favicon.ico" else path.lstrip("/")
            file_path = STATIC_DIR / name
            if file_path.exists():
                body = file_path.read_bytes()
                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    "application/manifest+json" if name.endswith(".json")
                    else "application/javascript" if name.endswith(".js")
                    else "text/css; charset=utf-8" if name.endswith(".css")
                    else "text/plain; charset=utf-8" if name.endswith(".txt")
                    else "image/svg+xml",
                )
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self._json({"error": "not found"}, 404)
        elif path == "/health":
            self._json({"ok": True, "updatedAt": STATE["updatedAt"]})
        elif self.path.startswith("/api/backtest-novembro"):
            # Parâmetros históricos de novembro/2026 para o robô de
            # replay (público, somente leitura, sem segredos).
            from urllib.parse import parse_qs, urlparse
            query = parse_qs(urlparse(self.path).query)
            try:
                dia_bt = int((query.get("dia") or ["0"])[0])
                if not 1 <= dia_bt <= 30:
                    raise ValueError
            except ValueError:
                self._json({"ok": False, "erro": "informe ?dia=1..30"}, 400)
                return
            resultado_bt = parametros_historicos_novembro(dia_bt)
            self._json(resultado_bt, 200 if resultado_bt.get("ok") else 502)
        elif path in ("/api/parametros.json", "/api/parametros"):
            # API pública e somente leitura para o .bat compartilhável:
            # só os parâmetros do indicador, sem viés, níveis, agenda,
            # configurações ou qualquer segredo. Sem chave nem sessão.
            with LOCK:
                params = STATE.get("params") or {}
                vtc = STATE.get("vtc") or {}
            valores = {item.get("key"): item.get("value")
                       for item in params.get("items") or []}
            dxy_final = bool(params.get("dxyFinal"))
            operacao_iso = params.get("operacaoIso") or ""
            dia = mes = ano = None
            try:
                data_op = datetime.fromisoformat(operacao_iso).date()
                dia, mes, ano = data_op.day, data_op.month, data_op.year
            except Exception:
                pass
            config = load_config()
            vtc_fechado = vtc.get("status") == "fechado"
            vtc_params = None
            if vtc_fechado:
                vtc_params = {
                    "VTC_Ptax": vtc.get("ptax"),
                    "VTC_FRP0": vtc.get("frp0"),
                    "VTC_Stress": config.get("vtcStress", 10),
                    "VTC_DeltaBaixa": config.get("vtcDeltaBaixa", 0.0045),
                    "VTC_DeltaAlta": config.get("vtcDeltaAlta", 0.005),
                }
            self._json({
                "ok": True,
                "servico": "Charral - parametros publicos do indicador",
                "versao": 1,
                "diaOperacao": params.get("diaOperacao"),
                "operacaoIso": operacao_iso or None,
                "dia": dia, "mes": mes, "ano": ano,
                "atualizadoEm": params.get("atualizadoEm"),
                "dxyFinal": dxy_final,
                "dxyColetadoEm": params.get("dxyColetadoEm"),
                "fontes": {
                    item.get("key"): item.get("source")
                    for item in params.get("items") or []
                },
                "parametros": {
                    "DOLAnterior": valores.get("DOLAnterior"),
                    # Antes das 08:55 o DXY do dia ainda não existe:
                    # vai nulo para nenhum cliente usar valor provisório.
                    "DXY0855": valores.get("DXY0855") if dxy_final else None,
                    "TaxaDI": (round(valores["TaxaDI"],2) if isinstance(valores.get("TaxaDI"),(int,float)) else valores.get("TaxaDI")),
                    "USDComercial": valores.get("USDComercial"),
                    "DiasDI": valores.get("DiasDI"),
                },
                "vtc": {
                    "status": vtc.get("status") or "aguardando",
                    "fechado": vtc_fechado,
                    "fechaEm": vtc.get("fechaEm") or "10:15 BRT",
                    "fechadoEm": vtc.get("fechadoEm"),
                    "parametros": vtc_params,
                },
            })
        elif path == "/api/config":
            if not _require_admin(self):
                return
            config = load_config()
            self._json({"ok": True, "config": public_config(config)})
        elif path == "/api/state":
            with LOCK:
                snapshot = dict(STATE)
                snapshot["bcbFlag"] = dict(BCB_FLAG)
            now = datetime.now(BRT)
            snapshot["chart"] = dict(snapshot.get("wdoDaily") or {
                "session": None, "expectedSession": None, "marketOpen": False,
                "status": "empty", "source": "brapi WDO · fim do dia",
                "symbol": _simbolo_wdo_vigente(datetime.now(BRT).date()),
                "candles": [], "reference": None,
            })
            chart_open = wdo_session(now)[1]
            snapshot["chart"]["marketOpen"] = chart_open
            snapshot["chart"]["intraday"] = snapshot.pop("wdoMinute", None)
            candles = snapshot["chart"].get("candles") or []
            last_close = candles[-1].get("close") if candles else None
            if last_close is not None:
                price_snapshot = dict(snapshot.get("price") or {})
                # Fora do pregão, o último fechamento é a referência operacional
                # visível; continua separado da cotação spot e não vira sinal ao vivo.
                price_snapshot["displayWdo"] = last_close
                price_snapshot["displayWdoSource"] = candles[-1].get("source") or "último fechamento WDO"
                price_snapshot["displayWdoAt"] = candles[-1].get("date")
                snapshot["price"] = price_snapshot
            snapshot["outlook"] = wdo_daily_outlook(snapshot["chart"], now)
            chart = snapshot["chart"] or {}
            chart_candle = chart.get("lastCandleAt")
            snapshot["marketReferences"] = display_market_references(
                snapshot.get("params"), chart, snapshot.get("price") or {}, snapshot.get("vtc")
            )
            if not snapshot.get("extremos"):
                snapshot["extremos"] = snapshot["marketReferences"].get("extremos")
            _candles = snapshot["chart"].get("candles") or []
            _last_date = (_candles[-1].get("date") if _candles else None)
            snapshot["chart"]["stale"] = bool(chart_open and _last_date != now.date().isoformat())
            snapshot["chart"]["staleLabel"] = ("DADO VELHO - ultimo candle " + str(_last_date)) if snapshot["chart"]["stale"] else None
            # nao expor historico interno alem do necessario
            snapshot.pop("whatsappLast", None)
            snapshot["market"] = {
                "status": "open" if chart_open else "closed",
                "label": "MERCADO ABERTO" if chart_open else "MERCADO FECHADO",
                "lastCandleAt": chart_candle,
                "source": chart.get("source") or "—",
                "displayPolicy": "Último fechamento exibido; dados antigos não entram no score.",
            }
            bias = snapshot.get("bias") or {}
            snapshot["dataQuality"] = {
                "score": bias.get("confidence", 0),
                "coverage": bias.get("coverage", bias.get("freshPct", 0)),
                "decisionReady": bool(bias.get("decisionReady")),
                "staleCount": sum(1 for row in bias.get("signals", []) if row.get("stale")),
                "activeCount": sum(1 for row in bias.get("signals", []) if row.get("active")),
            }
            snapshot["config"] = {
                "approachDistance": load_config().get("approachDistance", 5)
            }
            snapshot["touches"] = recent_touches()
            snapshot["scoreHistory"] = score_history()
            snapshot["priceHistory"] = price_history()
            snapshot["nowBrt"] = now.strftime("%d/%m/%Y %H:%M:%S BRT")
            self._json(snapshot)
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw or b"{}")
        except Exception:
            payload = {}
        if self.path == "/api/config/login":
            if not ADMIN_PASSWORD:
                self._json({"ok": False, "error": "Senha administrativa não configurada no servidor."}, 503)
                return
            password = str(payload.get("password") or "")
            if not hmac.compare_digest(password, ADMIN_PASSWORD):
                self._json({"ok": False, "error": "Senha incorreta."}, 401)
                return
            self._json({"ok": True, "user": ADMIN_USER})
        elif self.path == "/api/params/refresh":
            # Parâmetros são fixos por regra: base às 20h de dia útil,
            # DXY0855 às 08:55. Sem atualização manual fora de hora.
            self._json({
                "ok": False,
                "error": "Parâmetros fixos: base às 20h de dia útil, DXY0855 às 08:55 BRT.",
            }, 409)
        elif self.path == "/api/config/brapi-key":
            if not _require_admin(self):
                return
            if not isinstance(payload, dict):
                self._json({"ok": False, "error": "Corpo inválido."}, 400)
                return
            api_key = payload.get("apiKey")
            if not isinstance(api_key, str):
                self._json({"ok": False, "error": "Informe uma chave brapi válida."}, 400)
                return
            api_key = api_key.strip()
            if not api_key or len(api_key) > 8192 or any(ch in api_key for ch in "\r\n\x00"):
                self._json({"ok": False, "error": "Chave vazia ou formato inválido."}, 400)
                return
            secret_dir = DATA_DIR / "secrets"
            secret_file = secret_dir / "brapi_api_key"
            temp_file = secret_dir / "brapi_api_key.tmp"
            try:
                secret_dir.mkdir(parents=True, exist_ok=True)
                try:
                    os.chmod(secret_dir, 0o700)
                except OSError:
                    pass
                with open(temp_file, "w", encoding="utf-8") as secret:
                    secret.write(api_key)
                    secret.flush()
                    os.fsync(secret.fileno())
                try:
                    os.chmod(temp_file, 0o600)
                except OSError:
                    pass
                os.replace(temp_file, secret_file)
                try:
                    os.chmod(secret_file, 0o600)
                except OSError:
                    pass
            except OSError:
                try:
                    temp_file.unlink(missing_ok=True)
                except OSError:
                    pass
                self._json({"ok": False, "error": "Não foi possível gravar a chave no armazenamento protegido."}, 500)
                return
            BRAPI._warned_missing_key = False
            BRAPI.last_error = None
            self._json({"ok": True, "configured": True})
        elif self.path == "/api/config":
            if not _require_admin(self):
                return
            config = load_config()
            if "manualParams" in payload:
                raw_manual = payload.get("manualParams") or {}
                raw_values = raw_manual.get("values") if isinstance(raw_manual, dict) else None
                if not isinstance(raw_values, dict):
                    self._json({"ok": False, "error": "Par\u00e2metros manuais inv\u00e1lidos."}, 400)
                    return
                limits = {"DOLAnterior": (1000, 100000), "DXY0855": (-20, 20),
                          "TaxaDI": (0, 100), "USDComercial": (1000, 10000), "DiasDI": (1, 252)}
                manual_values = {}
                for key, raw_value in raw_values.items():
                    if key not in limits:
                        self._json({"ok": False, "error": f"Par\u00e2metro n\u00e3o permitido: {key}."}, 400)
                        return
                    if raw_value in (None, ""):
                        continue
                    if isinstance(raw_value, bool):
                        self._json({"ok": False, "error": f"Valor inv\u00e1lido para {key}."}, 400)
                        return
                    try:
                        number = float(raw_value)
                    except (TypeError, ValueError):
                        self._json({"ok": False, "error": f"Valor inv\u00e1lido para {key}."}, 400)
                        return
                    low, high = limits[key]
                    if (not math.isfinite(number) or not low <= number <= high
                            or (key == "DiasDI" and not number.is_integer())
                            or (key == "DOLAnterior" and abs(number * 2 - round(number * 2)) > 1e-8)):
                        self._json({"ok": False, "error": f"{key} fora do intervalo permitido ({low} a {high})."}, 400)
                        return
                    manual_values[key] = int(number) if key == "DiasDI" else number
                target = operacao_alvo(datetime.now(BRT)).isoformat()
                config["manualParams"] = {"operacao": target, "values": manual_values}
            if "whatsappApiUrl" in payload:
                api_url = str(payload.get("whatsappApiUrl") or "").strip()
                if api_url and not api_url.startswith("https://"):
                    self._json({"ok": False, "error": "A API precisa começar com https://"}, 400)
                    return
                config["whatsappApiUrl"] = api_url
            if "whatsappDestination" in payload:
                destination = str(payload.get("whatsappDestination") or "").strip()
                if destination:
                    digits = "".join(ch for ch in destination if ch.isdigit())
                    if len(digits) < 10:
                        self._json({"ok": False, "error": "Destino inválido: informe número com DDI/DDD ou ID do grupo."}, 400)
                        return
                config["whatsappDestination"] = destination
            for key in ("whatsappEnabled", "alertTouch", "alertApproach",
                        "alertNews", "alertPreOpen"):
                if key in payload:
                    config[key] = bool(payload[key])
            if isinstance(payload.get("levelAlerts"), dict):
                current = dict(config.get("levelAlerts") or {})
                for key in ("maxima", "abertura", "precoJusto", "minima"):
                    if key in payload["levelAlerts"]:
                        current[key] = bool(payload["levelAlerts"][key])
                config["levelAlerts"] = current
            if "approachDistance" in payload:
                try:
                    config["approachDistance"] = max(
                        1, min(50, int(payload["approachDistance"]))
                    )
                except Exception:
                    pass
            for key in ("vtcStress", "vtcDeltaBaixa", "vtcDeltaAlta"):
                if key in payload:
                    try:
                        config[key] = float(payload[key])
                    except Exception:
                        pass
            if "vtcFrp0Manual" in payload:
                raw = payload.get("vtcFrp0Manual")
                if raw in (None, ""):
                    config["vtcFrp0Manual"] = None
                else:
                    try:
                        config["vtcFrp0Manual"] = float(raw)
                    except Exception:
                        pass
            if not save_config(config):
                self._json({"ok": False, "error": "N\u00e3o foi poss\u00edvel persistir as configura\u00e7\u00f5es."}, 500)
                return
            if "manualParams" in payload:
                params = atualizar_params_agendados()
                with LOCK:
                    STATE["params"] = params
                    STATE["levels"] = compute_levels(params)
                    STATE["extremos"] = compute_extremos(params)
            self._json({"ok": True, "config": public_config(config)})
        elif self.path == "/api/config/test-whatsapp":
            if not _require_admin(self):
                return
            ok, detail = send_whatsapp(
                "✅ CHARRAL conectado — alertas de toque, aproximação, "
                "notícia 3 estrelas e pré-abertura serão enviados aqui.",
                "test",
            )
            self._json({"ok": ok, "detail": detail}, 200 if ok else 502)
        elif self.path == "/api/bcb-flag":
            BCB_FLAG["active"] = bool(payload.get("active"))
            BCB_FLAG["since"] = (
                datetime.now(BRT).strftime("%H:%M BRT") if BCB_FLAG["active"] else None
            )
            self._json({"ok": True, "bcbFlag": BCB_FLAG})
        else:
            self._json({"error": "not found"}, 404)


def main():
    for target in (collector_loop, params_loop, calendar_loop, price_loop, wdo_daily_loop, wdo_minute_loop):
        threading.Thread(target=target, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"Charral rodando na porta {PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
