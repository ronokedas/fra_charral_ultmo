# CHARRAL - macro alert research

## Reproduce

1. Fetch public Yahoo M5 candles (last 59 days): `python fetch_macro_history.py`.
2. Rebuild the 21 market signals with closed candles and compute USD/BRL spot-proxy forward returns: `python run_macro_alert_backtest.py`.
3. Explore thresholds using TRAIN data only: `python explore_train_thresholds.py`.

Outputs: `macro-alert-backtest.md` and `.json`. Raw `yahoo-59d-5m.json.gz` and the local SQLite copy are excluded from Git.

## Current result

43 sessions, 4,182 eligible timestamps, 22 symbols fetched without errors, 3 bars meeting the extreme gate and 1 episode after two consecutive M5 confirmations. The episode is in validation; there are none in out-of-sample. Less strict candidates generated only 2 and 3 training episodes. Verdict: INCONCLUSIVE; operational sound/banner must remain disabled.

## Limitations

Yahoo is an unofficial indicative feed. `BRL=X` is a spot proxy, not B3 DOL/WDO futures. Historical BCB intervention flags, exact publication timestamps, B3 price-quality gate, spread and slippage are unavailable. This is not an execution backtest or a probability estimate.
