# CHARRAL - macro extreme alert historical backtest

Period: 2026-10-13 through 2026-12-11 UTC.
Trading sessions: 43; eligible timestamps: 4,182; raw extreme bars: 3; episodes after two consecutive closed M5 bars: 1.

## Results by chronological split

### Train (through 2026-11-11)

| Horizon | Signals | Directional hit rate | Mean signed return | Median signed return | Baseline USD/BRL up rate |
|---:|---:|---:|---:|---:|---:|
| 15 min | 0 | N/A | N/A | N/A | 48.6% |
| 30 min | 0 | N/A | N/A | N/A | 49.5% |
| 60 min | 0 | N/A | N/A | N/A | 50.1% |

### Validation (through 2026-11-26)

| Horizon | Signals | Directional hit rate | Mean signed return | Median signed return | Baseline USD/BRL up rate |
|---:|---:|---:|---:|---:|---:|
| 15 min | 1 | 0.0% | 0.00000% | 0.00000% | 54.6% |
| 30 min | 1 | 100.0% | +0.03410% | +0.03410% | 56.8% |
| 60 min | 1 | 0.0% | -0.26941% | -0.26941% | 59.4% |

### Out of sample (2026-11-27 through 2026-12-11)

| Horizon | Signals | Directional hit rate | Mean signed return | Median signed return | Baseline USD/BRL up rate |
|---:|---:|---:|---:|---:|---:|
| 15 min | 0 | N/A | N/A | N/A | 53.2% |
| 30 min | 0 | N/A | N/A | N/A | 54.1% |
| 60 min | 0 | N/A | N/A | N/A | 54.9% |

## Threshold exploration (TRAIN only)

| Variant | Overall score | Relative score | Concordance | Train episodes |
|---|---:|---:|---:|---:|
| Current extreme | 70 | 65 | 75% | 0 |
| Strong candidate | 60 | 55 | 65% | 2 |
| Moderate candidate | 55 | 50 | 60% | 3 |

No variant reached 10 train episodes. No threshold was selected or applied; validation and OOS were not used to tune.

## Single observed episode

2026-11-18 BUY; score 70, relative score 96, concordance 80%. The trigger time is the second confirming closed M5 candle. Forward USD/BRL spot-proxy returns from that confirmation: 15m 0.00000%, 30m +0.03410%, 60m -0.26941%.

## Method and limitations

- Thresholds were frozen before evaluation: score >=70, relative >=65, concordance >=75%, freshness >=90%, two aligned emerging signals including EUR/BRL, and at least one fresh global DXY/EURUSD signal.
- Reconstructed from Yahoo Finance chart API M5 closes, 22 symbols, 59-day window, 0 fetch errors. Signals use only closed candles available at decision time.
- The outcome is Yahoo `BRL=X`, an indicative USD/BRL spot proxy, not B3 DOL/WDO futures.
- Historical BCB intervention, exact publication timestamps, Mesa/B3 price-quality gate, spreads and slippage are not reconstructed. Yahoo is unofficial and can have gaps/revisions.
- This measures directional association only, not a tradable strategy or calibrated probability.

## Verdict

INCONCLUSIVE. One validation episode and zero OOS episodes cannot validate the thresholds. Keep operational alerts disabled and continue shadow collection. Minimum future gate: 30 total episodes, at least 10 in each chronological split, and consistent directional performance against baseline. These are sample-size gates, not a guarantee of statistical significance.
