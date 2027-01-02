import pytest

from backend.app.services.stripe_invoice_money import format_stripe_invoice_amount


@pytest.mark.parametrize(('minor', 'currency', 'expected'), [
    (6999, 'CAD', '69.99 CAD'),
    (123456, 'TRY', '1,234.56 TRY'),
    (123456, 'RON', '1,234.56 RON'),
    (123456, 'JPY', '123,456 JPY'),
    (123456, 'KRW', '123,456 KRW'),
    (123456, 'VND', '123,456 VND'),
    (123456, 'XAF', '123,456 XAF'),
    (123456, 'MGA', '123,456 MGA'),
    (500, 'ISK', '5 ISK'),
    (500, 'UGX', '5 UGX'),
    (501, 'UGX', '5.01 UGX'),
    (1045, 'HUF', '10.45 HUF'),
    (1045, 'TWD', '10.45 TWD'),
    (-123456, 'JPY', '-123,456 JPY'),
    (None, 'USD', '0.00 USD'),
    (99999999999999, 'USD', '999,999,999,999.99 USD'),
])
def test_stripe_invoice_amount_is_exact(minor, currency, expected):
    assert format_stripe_invoice_amount(minor, currency) == expected


def test_french_format_preserves_provider_units():
    assert format_stripe_invoice_amount(123456, 'cad', french=True) == '1 234,56 CAD'
    assert format_stripe_invoice_amount(123456, 'jpy', french=True) == '123 456 JPY'
