"""Versioned decimal-unit snapshot for the new journal only.

Reference: active ISO 4217 code/minor-unit table as of 2026-01-01,
https://en.wikipedia.org/wiki/ISO_4217#Active_codes_(list_one)
The SIX primary XML endpoint could not be retrieved in this environment.
SIX publishes the official list at https://www.six-group.com/en/products-services/financial-information/market-reference-data/data-standards.html.
This snapshot is not a certification of payment-provider support, and the
minor unit is the ISO decimal representation, not necessarily a physical coin.
Existing ledgers must retain the exponent persisted with their period.
"""
from __future__ import annotations

CURRENCY_UNIT_SNAPSHOT = "iso4217-decimal-2026-01-01-secondary"
_GROUPS = {
    0: "BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX UYI VND VUV XAF XOF XPF".split(),
    2: "AED AFN ALL AMD AOA ARS AUD AWG AZN BAM BBD BDT BMD BND BOB BOV BRL BSD BTN BWP BYN BZD CAD CDF CHE CHF CHW CNY COP COU CRC CUP CVE CZK DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GTQ GYD HKD HNL HTG HUF IDR ILS INR IRR JMD KES KGS KHR KPW KYD KZT LAK LBP LKR LRD LSL MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MXV MYR MZN NAD NGN NIO NOK NPR NZD PAB PEN PGK PHP PKR PLN QAR RON RSD RUB SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TOP TRY TTD TWD TZS UAH USD USN UYU UZS VED VES WST XAD XCD XCG YER ZAR ZMW ZWG".split(),
    3: "BHD IQD JOD KWD LYD OMR TND".split(),
    4: "CLF UYW".split(),
}
CURRENCY_MINOR_UNITS = {code: digits for digits, codes in _GROUPS.items() for code in codes}


def currency_minor_unit(currency: str) -> int:
    try:
        return CURRENCY_MINOR_UNITS[currency]
    except KeyError as exc:
        raise ValueError("currency_minor_units_unverified") from exc

