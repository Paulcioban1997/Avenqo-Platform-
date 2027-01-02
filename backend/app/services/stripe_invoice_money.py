"""Format Stripe invoice amounts without changing stored provider units.

Stripe charge amounts are not identical to ISO 4217 accounting units.
Reference: https://docs.stripe.com/currencies#zero-decimal
ISK and UGX are transmitted in hundredths despite whole-unit settlement.
HUF and TWD payout restrictions do not apply to invoice charge amounts.
"""

from decimal import Decimal


STRIPE_ZERO_DECIMAL = frozenset({
    "BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA",
    "PYG", "RWF", "VND", "VUV", "XAF", "XOF", "XPF",
})


def format_stripe_invoice_amount(amount_minor: int | None, currency: str, *, french: bool = False) -> str:
    """Use exact decimal arithmetic for a persisted Stripe invoice amount.

    This formatter does not imply commercial eligibility for any currency.
    Keep fractional ISK/UGX values visible if ever supplied by the provider,
    rather than silently rounding an inconsistent historical record.
    """
    code = currency.upper()
    exponent = 0 if code in STRIPE_ZERO_DECIMAL else 2
    amount = Decimal(amount_minor or 0).scaleb(-exponent)
    if code in {"ISK", "UGX"} and amount == amount.to_integral_value():
        exponent = 0
    formatted = f"{amount:,.{exponent}f}"
    if french:
        formatted = formatted.replace(",", " ").replace(".", ",")
    return f"{formatted} {code}"
