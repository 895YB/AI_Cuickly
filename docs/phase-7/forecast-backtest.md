# Forecast backtest

Generated 2026-12-09 by `python -m app.spend.backtest_report`. Usage-based spend only (subscriptions are fixed and forecast exactly).

Every series is demo or synthetic data. None is customer data.

Month-end forecasts made on days 5, 10, 15, 20, 25 of each of the last 8 complete months, compared with the actual month total.

| Series | Data | Forecasts | Month-end MAPE | Worst | Actual inside band | Band type | 7-day MAPE |
|---|---|---:|---:|---:|---:|---|---:|
| Demo workspace (demo-a) | demo | 40 | 1.3% | 6.9% | 28/40 (70%) | backtest 40 | 4.7% |
| Demo workspace (demo-b) | demo | 40 | 1.3% | 6.7% | 26/40 (65%) | backtest 40 | 4.7% |
| Demo workspace (demo-c) | demo | 40 | 1.1% | 7.3% | 25/40 (62%) | backtest 40 | 4.8% |
| Weekly pattern, 8% noise | synthetic | 40 | 1.2% | 4.6% | 31/40 (78%) | backtest 40 | 2.5% |
| Weekly pattern + 3%/week growth | synthetic | 40 | 1.9% | 4.7% | 26/40 (65%) | backtest 40 | 4.1% |
| Weekly pattern + 40% step up | synthetic | 40 | 2.4% | 10.4% | 24/40 (60%) | backtest 40 | 3.8% |
| Weekly pattern + 4% of days at 3x | synthetic | 40 | 6.6% | 28.5% | 29/40 (72%) | backtest 40 | 17.2% |
| No pattern, heavy noise (lognormal 0.35) | synthetic | 40 | 7.1% | 22.3% | 27/40 (68%) | backtest 40 | 16.0% |

How to read it: the band is the 10th to 90th percentile of the method's own past 7-day errors, so ideally about 80% of actuals land inside it. In these runs 60-78% did: the band is somewhat narrow, most of all after a step change, until the new level is in the history. Treat it as a guide, not a guarantee.

