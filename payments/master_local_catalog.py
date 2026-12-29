"""Country-bound Master subscription tariff contract.

Amounts are provider minor units, not converted or inferred from a locale.
A foreign currency becomes sellable only when all six approved offers exist
as distinct immutable Stripe Prices with the same verified tariff.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

COUNTRY_CURRENCY = {
    "CA": "CAD",
    "US": "USD",
    "MX": "MXN",
    "ES": "EUR",
    "PT": "EUR",
    "FR": "EUR",
    "DE": "EUR",
    "IT": "EUR",
    "NL": "EUR",
    "GR": "EUR",
    "RO": "RON",
    "PL": "PLN",
    "CZ": "CZK",
    "SE": "SEK",
    "GB": "GBP",
    "CH": "CHF",
    "UA": "UAH",
    "GE": "GEL",
    "AM": "AMD",
    "TR": "TRY",
    "JP": "JPY",
    "CN": "CNY",
    "KR": "KRW",
    "IN": "INR",
    "BD": "BDT",
    "PK": "PKR",
    "NP": "NPR",
    "VN": "VND",
    "TH": "THB",
    "ID": "IDR",
    "MY": "MYR",
    "PH": "PHP",
    "KH": "KHR",
    "MN": "MNT",
    "AU": "AUD",
    "NZ": "NZD",
    "EG": "EGP",
    "IL": "ILS",
    "MA": "MAD",
    "ZA": "ZAR",
    "KE": "KES",
    "ET": "ETB",
    "BR": "BRL",
    "RU": "RUB",
    "SA": "SAR",
    "IR": "IRR",
    "NG": "NGN",
    "LK": "LKR",
    "MM": "MMK"
}
COUNTRY_NAMES = {
    "CA": [
        "Canada",
        "Canada"
    ],
    "US": [
        "United States",
        "États-Unis"
    ],
    "MX": [
        "Mexico",
        "Mexique"
    ],
    "ES": [
        "Spain",
        "Espagne"
    ],
    "PT": [
        "Portugal",
        "Portugal"
    ],
    "FR": [
        "France",
        "France"
    ],
    "DE": [
        "Germany",
        "Allemagne"
    ],
    "IT": [
        "Italy",
        "Italie"
    ],
    "NL": [
        "Netherlands",
        "Pays-Bas"
    ],
    "GR": [
        "Greece",
        "Greece"
    ],
    "RO": [
        "Romania",
        "Roumanie"
    ],
    "PL": [
        "Poland",
        "Poland"
    ],
    "CZ": [
        "Czech Republic",
        "Czech Republic"
    ],
    "SE": [
        "Sweden",
        "Sweden"
    ],
    "GB": [
        "United Kingdom",
        "Royaume-Uni"
    ],
    "CH": [
        "Switzerland",
        "Suisse"
    ],
    "UA": [
        "Ukraine",
        "Ukraine"
    ],
    "GE": [
        "Georgia",
        "Georgia"
    ],
    "AM": [
        "Armenia",
        "Armenia"
    ],
    "TR": [
        "Turkey",
        "Turkey"
    ],
    "JP": [
        "Japan",
        "Japon"
    ],
    "CN": [
        "China",
        "China"
    ],
    "KR": [
        "South Korea",
        "South Korea"
    ],
    "IN": [
        "India",
        "India"
    ],
    "BD": [
        "Bangladesh",
        "Bangladesh"
    ],
    "PK": [
        "Pakistan",
        "Pakistan"
    ],
    "NP": [
        "Nepal",
        "Nepal"
    ],
    "VN": [
        "Vietnam",
        "Vietnam"
    ],
    "TH": [
        "Thailand",
        "Thailand"
    ],
    "ID": [
        "Indonesia",
        "Indonesia"
    ],
    "MY": [
        "Malaysia",
        "Malaysia"
    ],
    "PH": [
        "Philippines",
        "Philippines"
    ],
    "KH": [
        "Cambodia",
        "Cambodia"
    ],
    "MN": [
        "Mongolia",
        "Mongolia"
    ],
    "AU": [
        "Australia",
        "Australie"
    ],
    "NZ": [
        "New Zealand",
        "Nouvelle-Zélande"
    ],
    "EG": [
        "Egypt",
        "Egypt"
    ],
    "IL": [
        "Israel",
        "Israel"
    ],
    "MA": [
        "Morocco",
        "Maroc"
    ],
    "ZA": [
        "South Africa",
        "Afrique du Sud"
    ],
    "KE": [
        "Kenya",
        "Kenya"
    ],
    "ET": [
        "Ethiopia",
        "Ethiopia"
    ],
    "BR": [
        "Brazil",
        "Brésil"
    ],
    "RU": [
        "Russia",
        "Russia"
    ],
    "SA": [
        "Saudi Arabia",
        "Saudi Arabia"
    ],
    "IR": [
        "Iran",
        "Iran"
    ],
    "NG": [
        "Nigeria",
        "Nigeria"
    ],
    "LK": [
        "Sri Lanka",
        "Sri Lanka"
    ],
    "MM": [
        "Myanmar",
        "Myanmar"
    ]
}
OFFERS = tuple((plan, period) for plan in ("base", "professional", "enterprise") for period in ("month", "year"))
CAD_AMOUNTS = {
    ("base", "month"): 6999, ("base", "year"): 74999,
    ("professional", "month"): 19999, ("professional", "year"): 214999,
    ("enterprise", "month"): 44999, ("enterprise", "year"): 479999,
}
ZERO_DECIMAL = frozenset({"JPY", "KRW", "VND"})
# Current jurisdiction controls are independent of UI locale.
# Additional account/provider restrictions still apply.
PAYMENT_BLOCKED = frozenset({"IR", "RU"})

class LocalTariffError(ValueError):
    pass

@dataclass(frozen=True)
class LocalTariff:
    price_id: str
    currency: str
    minor_amount: int
    plan: str
    interval: str

    @property
    def major_amount(self) -> Decimal:
        return Decimal(self.minor_amount) / (1 if self.currency in ZERO_DECIMAL else 100)

def billing_country(code: str) -> tuple[str, str]:
    country = code.strip().upper()
    if country not in COUNTRY_CURRENCY:
        raise LocalTariffError("Unknown billing country")
    if country in PAYMENT_BLOCKED:
        raise LocalTariffError("Billing unavailable for this country")
    return country, COUNTRY_CURRENCY[country]

def country_matches(country_code: str, country_value: str) -> bool:
    normalized = country_value.strip().casefold()
    return country_code.casefold() == normalized or any(
        value.casefold() == normalized for value in COUNTRY_NAMES.get(country_code, [])
    )

def parse_local_tariffs(value: object) -> dict[str, dict[str, dict[str, str | int]]]:
    """The JSON mapping is currency -> offer key -> price_id and amount_minor.

    Partial currency catalogs, duplicate IDs, CAD overrides, and non-positive
    amounts are rejected instead of displaying an unpayable price.
    """
    if value is None or value == "" or value == {}:
        return {}
    if isinstance(value, str):
        import json
        value = json.loads(value)
    if not isinstance(value, dict):
        raise LocalTariffError("Local tariff catalog must be an object")
    expected = {f"{plan}:{period}" for plan, period in OFFERS}
    allowed = set(COUNTRY_CURRENCY.values()) - {"CAD", "IRR", "RUB"}
    result: dict[str, dict[str, dict[str, str | int]]] = {}
    ids: set[str] = set()
    for currency, tariffs in value.items():
        if currency not in allowed or not isinstance(tariffs, dict) or set(tariffs) != expected:
            raise LocalTariffError("Each supported foreign currency requires exactly six tariffs")
        result[currency] = {}
        for offer, entry in tariffs.items():
            if not isinstance(entry, dict) or set(entry) != {"price_id", "amount_minor"}:
                raise LocalTariffError("Invalid tariff definition")
            price_id, amount = entry["price_id"], entry["amount_minor"]
            if not isinstance(price_id, str) or not price_id.startswith("price_") or price_id in ids:
                raise LocalTariffError("Each tariff requires a distinct Stripe price ID")
            if type(amount) is not int or amount <= 0 or amount > 99_999_999:
                raise LocalTariffError("Invalid minor-unit amount")
            ids.add(price_id)
            result[currency][offer] = {"price_id": price_id, "amount_minor": amount}
    return result

def local_tariff(catalog: Mapping[str, Mapping[str, Mapping[str, str | int]]], currency: str,
                 plan: str, interval: str) -> LocalTariff:
    key = f"{plan}:{interval}"
    entry = catalog.get(currency, {}).get(key)
    if entry is None:
        raise LocalTariffError("No verified tariff configured for requested currency and offer")
    return LocalTariff(str(entry["price_id"]), currency, int(entry["amount_minor"]), plan, interval)

def verify_tariff(tariff: LocalTariff, remote: Mapping[str, Any], *, test_mode: bool) -> LocalTariff:
    if (remote.get("id") != tariff.price_id or remote.get("active") is not True
            or remote.get("livemode") is not (not test_mode)
            or remote.get("currency") != tariff.currency.lower()
            or remote.get("unit_amount") != tariff.minor_amount
            or remote.get("interval") != tariff.interval):
        raise LocalTariffError("Stripe tariff mismatch; no payment may be created")
    return tariff
