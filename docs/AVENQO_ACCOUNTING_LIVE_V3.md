# AVENQO accounting live V3

Accounting already exposes live and historical modes. Ledger integrity uses `trial_balance.is_balanced` / `ledger_status.is_balanced` from confirmed entries.

This pass did not change accounting posting, tax packs, or prices. Live vs general-ledger consistency was not re-certified against a Sandbox database: NOT_RUN.

Comparative invoice workspace labels remain the existing accounting copy. Official **Analyses comparatives** is shown on live period comparisons and on the Enterprise Intelligence self-comparison card, where those capabilities already exist.
