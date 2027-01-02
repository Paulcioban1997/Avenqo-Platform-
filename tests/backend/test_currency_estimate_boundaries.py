from decimal import Decimal
from datetime import datetime, timedelta, timezone

import pytest

from backend.app.services.currency_service import CurrencyService
from backend.app.services.fx_service import FXRateRecord


def test_missing_or_unknown_currency_never_becomes_parity():
    service = CurrencyService()
    with pytest.raises(ValueError, match="UNKNOWN_EXCHANGE_RATE"):
        service.convert("199.99", "RON", "CAD")
    with pytest.raises(ValueError, match="MISSING_CURRENCY"):
        service.convert("199.99", "", "CAD")


def test_legacy_display_estimate_distinct_from_same_currency():
    service = CurrencyService()
    estimated = service.convert("100", "USD", "CAD")
    assert estimated.target_amount == Decimal("135.00")
    assert estimated.rate_basis == "historical_estimate"
    unchanged = service.convert("100", "CAD", "CAD")
    assert unchanged.rate_basis == "same_currency"
    assert unchanged.target_amount == Decimal("100")


@pytest.mark.parametrize("rate", [Decimal("NaN"), Decimal("Infinity"), Decimal("0"), Decimal("-1")])
def test_invalid_reference_fx_not_economically_fresh(rate):
    now = datetime.now(timezone.utc)
    record = FXRateRecord("USD", "CAD", rate, "fixture", now.date().isoformat(), now, now + timedelta(hours=1))
    assert record.is_economically_stale(now.date())
