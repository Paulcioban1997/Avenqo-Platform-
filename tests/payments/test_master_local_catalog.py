from decimal import Decimal
import pytest
from payments.master_local_catalog import (
    COUNTRY_CURRENCY, CAD_AMOUNTS, OFFERS, LocalTariffError,
    billing_country, country_matches, local_tariff, parse_local_tariffs, verify_tariff,
)

def configured(currency="USD"):
    return {currency: {f"{plan}:{period}": {"price_id": f"price_fixture_{plan}_{period}_{currency}", "amount_minor": index + 5000}
        for index, (plan, period) in enumerate(OFFERS)}}

def test_49_countries_and_cad_anchors():
    assert len(COUNTRY_CURRENCY) == 49
    assert len(set(COUNTRY_CURRENCY.values())) == 43
    assert CAD_AMOUNTS["enterprise", "year"] == 479999

@pytest.mark.parametrize("country,currency", [("US","USD"),("FR","EUR"),("CA","CAD"),("NZ","NZD"),("JP","JPY")])
def test_billing_currency_follows_country(country, currency):
    assert billing_country(country) == (country, currency)

def test_country_name_matches_existing_clients():
    assert country_matches("US", "États-Unis")
    assert country_matches("US", "United States")
    assert not country_matches("US", "France")

@pytest.mark.parametrize("country", ["IR","RU","ZZ"])
def test_blocks_restricted_or_unknown_country(country):
    with pytest.raises(LocalTariffError):
        billing_country(country)

def test_immutable_foreign_price_and_minor_units():
    tariff = local_tariff(parse_local_tariffs(configured("JPY")), "JPY", "base", "month")
    assert tariff.major_amount == Decimal(5000)
    remote = {"id": tariff.price_id, "active": True, "livemode": False,
              "currency": "jpy", "unit_amount": 5000, "interval": "month"}
    assert verify_tariff(tariff, remote, test_mode=True) == tariff

@pytest.mark.parametrize("change", [{"currency":"cad"}, {"unit_amount":4999}, {"interval":"year"}, {"active":False}, {"livemode":True}, {"id":"price_wrong"}])
def test_mismatch_fails_closed(change):
    tariff = local_tariff(parse_local_tariffs(configured()), "USD", "base", "month")
    remote = {"id": tariff.price_id, "active": True, "livemode": False,
              "currency": "usd", "unit_amount": 5000, "interval": "month"}
    with pytest.raises(LocalTariffError):
        verify_tariff(tariff, remote | change, test_mode=True)

def test_missing_partial_duplicate_and_cad_override():
    with pytest.raises(LocalTariffError):
        local_tariff({}, "USD", "base", "month")
    partial = configured()
    del partial["USD"]["base:month"]
    with pytest.raises(LocalTariffError):
        parse_local_tariffs(partial)
    dup = configured()
    dup["USD"]["base:year"]["price_id"] = dup["USD"]["base:month"]["price_id"]
    with pytest.raises(LocalTariffError):
        parse_local_tariffs(dup)
    with pytest.raises(LocalTariffError):
        parse_local_tariffs(configured("CAD"))
