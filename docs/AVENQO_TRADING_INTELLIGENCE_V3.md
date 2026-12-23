# AVENQO trading intelligence V3

Trading routes expose status, instruments, candles, quotes, rankings, watchlist, ask, and backtest. There is no order-placement endpoint in `backend/app/routers/trading.py`.

Local audit used the combined accounting/trading pytest command recorded in `docs/AVENQO_ACCOUNTING_LIVE_V3.md`. Demo simulation keeps `brokerage: False`. No real orders were placed.

The local trading UI remains behind the unsigned-contract workspace gate.
