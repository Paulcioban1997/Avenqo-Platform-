# AVENQO accounting live V3

Accounting already exposes live and historical modes. Ledger integrity uses `trial_balance.is_balanced` / `ledger_status.is_balanced` from confirmed entries.

Local audit command:

```
ENVIRONMENT=test AUTH_JWT_SECRET=ci-secret-test-key-32-chars-long-minimum DATABASE_URL=sqlite:///:memory: PYTHONPATH=. python3 -m pytest tests/backend/test_accounting_accuracy_and_global_tax.py tests/backend/test_accounting_active_source.py tests/backend/test_accounting_ledger_headline_kpis.py tests/backend/test_accounting_unified_classification_and_rbac.py tests/backend/test_trading_demo.py tests/backend/test_trading_router_ask.py -q --tb=line
```

The combined accounting/trading run recorded `44 passed`. Log: `/tmp/avenqo-acct-trade.log`.

This pass did not change accounting posting, tax packs, or prices. The local accounting UI remains behind the unsigned-contract workspace gate, so no live ledger screenshot was taken. Comparative invoice workspace labels remain the existing accounting copy.
