# Crypto Funding-Rate and Basis Carry Backtest

A daily backtest of the delta-neutral cash-and-carry trade on BTC and ETH: long spot, short the perpetual swap, collect the 8-hourly funding payment. Run unlevered (1x: futures collateral = notional) and with 2x margin on the futures leg (collateral = 50% of notional), plus 5x as a stress case. Includes fees, slippage, a USD opportunity-cost rate, a margin-ratio / liquidation simulation, funding persistence statistics, a by-year regime table, and a walk-forward "only hold when trailing funding is high" filter.

## How to run
Python 3 with: matplotlib, numpy, pandas.
```
pip install matplotlib numpy pandas
python3 fetch_data.py   # optional: refresh data
python3 carry_backtest.py
```
Run from this folder. Cached data files are included, so no network is needed unless noted.

## Results (from the included run)
BTC (XBTUSD), 2020-01 to 2026-09:
- Mean funding rate annualised: 6.0%. Return on capital: 1x gross funding 3.6% APR, net 3.5% APR after 0.79% total costs; excess of USD rate 0.6% APR; Sharpe 0.37; vol 1.7%; max drawdown -4.3%.
- 2x margin: net 4.7% APR, excess 1.8%, Sharpe 0.80, max DD -5.6%. 5x: net 5.9%, Sharpe 1.05, max DD -7.0%, but 253 liquidation days.
- Funding positive on 73.4% of days; 8h autocorrelation lag1 0.74, lag3 0.56, lag21 0.25, lag90 0.15. P(next positive | prev positive) 0.86; P(next positive | prev negative) 0.41.
- Regime table (1x net APR by year): 2020 4.7%, 2021 9.1% (mean funding rate 15.4%), 2022 -1.2%, 2023 2.3%, 2024 5.9%, 2025 3.0%, 2026 YTD 0.0%.
- Walk-forward filter (threshold chosen every 90 days from {0,2,5,8,10,15}% on trailing 365d Sharpe): invested 24% of time, 35 switches, 1x net APR 4.6% (idle cash earns the USD rate), Sharpe 2.27, max DD -0.5%. This beats always-on mainly because it is flat during 2022 and 2026 and earns the USD rate there; the Sharpe is on excess of that rate and the vol is low because the strategy is mostly in cash.
- Basis P&L component (spot leg P&L + perp leg P&L, i.e. -(change in perp-spot spread)): +0.007% APR at 1x, essentially zero drift, but 1.5% annualised vol, about the same size as the whole carry, i.e. it is noise that dominates day-to-day P&L. Largest |perp-spot| gap in March 2020: 9.5% of price.
- 50/50 BTC+ETH 1x: net 13.6% APR, Sharpe 5.9, max DD -1.9% (dominated by ETH).

ETH (ETHUSD), same sample: mean funding rate 45.3% APR, positive on 99.4% of days, 1x net APR 23.7%, excess 20.8%, Sharpe 8.1, max DD -2.4%; 2x net 31.5%, Sharpe 8.4. By year 1x net APR: 2020 29.1%, 2021 55.2%, 2022 18.0%, 2023 16.2%, 2024 24.2%, 2025 11.1%, 2026 7.6%. The filter picked threshold 0 almost every period and made no improvement (Sharpe 7.9, net 22.5%).

Margin / crash windows (worst-case intraday, 30-day reset):
- BTC 1x: 0 liquidations in Mar 2020, May 2021, Nov 2022; minimum margin ratio 96%, 90%, 79%. Zero days below 10/20/50%. The short perp gains in a crash. Carry return in window: -1.3%, +0.2%, -0.4%. Funding fell as low as -410% annualised (Mar 2020 day), which is where the crash-time carry loss came from.
- BTC 2x: 0 liquidations in those windows; minimum ratio 47%, 42%, 34%; 6.5%, 48%, 40% of window days below 50%. Over the whole sample 2x had 27 liquidation-days (min ratio -17%), mostly rallies, not crashes.
- ETH 1x: May 2021 min ratio 11% (16% of days below 20%); whole sample 4 liquidation-days. ETH 2x: May 2021 9 liquidation-days (ratio -15%); 72 liquidation-days over the sample.

Full details: [NOTES.md](NOTES.md).

## Limitations
- Sharpe looks high for ETH (8+) and much lower for BTC (0.37 at 1x). The ETH figure is not credible as an achievable result: BitMEX ETHUSD is a thin market (some recent days trade only a few hundred contracts) and its persistently high funding likely reflects that, not something one can scale into. Treat BTC as the meaningful result.
- Sharpe from a strategy that earns smooth funding is inflated by low measured vol; it does not capture crash, exchange, counterparty, wallet, ADL, withdrawal-freeze, or de-peg risk. The March 2020 basis gap (9.5%) and the exchange outage that week are exactly what daily closes understate.
- Daily bars: intraday margin spikes only approximated by using the perp daily high on a day-by-day basis; funding computed with the prior-day close notional.
- Linear-contract approximation of inverse contracts; USD rates are my approximate assumption; no funding-rate look-ahead beyond the lagged 21-day signal but the threshold grid and reset frequency were my choices, not tuned exhaustively.
- Liquidation counts are for a strategy with no intramonth margin top-up and no unwinding after liquidation; a real operator would top up, so these are stress indicators.
- BitMEX only. Results do not generalise to Binance/Bybit funding, which I could not reach.
