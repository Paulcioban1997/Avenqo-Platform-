"""Prepare verified local price IDs in AVENQO's existing Stripe TEST account.

Dry run by default. No checkout, subscriptions, secret output or updates to old
prices. Uses the versioned amounts in the Master evidence matrix, *not* its
foreign-account price IDs. Apply only in the Railway Sandbox service context.
"""
import argparse
import csv
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ACCOUNT = "acct_1T1b69GuYLaLvT3Y"
REFERENCE_ACCOUNT = "acct_1Tg86nK4vojCzpX2"
VERSION = "20261229"
ANCHORS = {
    "base:month": ("price_1Url7TGuYLaLvT3YLZVn9Z1j", 6999),
    "base:year": ("price_1Url7TGuYLaLvT3YtOZljBVL", 74999),
    "professional:month": ("price_1Url7TGuYLaLvT3Y8HfFBoSD", 19999),
    "professional:year": ("price_1Url7TGuYLaLvT3YzMZCoPPI", 214999),
    "enterprise:month": ("price_1Url7UGuYLaLvT3YKVA2Y6LQ", 44999),
    "enterprise:year": ("price_1Url7UGuYLaLvT3Y87ML9ZFR", 479999),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_matrix(path):
    result = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    require(len(rows) == 249 and len({r['iso2'] for r in rows}) == 249, "Expected 249 unique territories")
    for row in rows:
        if row['commercial_status'] != 'TEST_ACCOUNT_MISMATCH':
            continue
        require(row['reference_account_not_for_billing'] == REFERENCE_ACCOUNT, "Unexpected reference account")
        currency = row['local_currency_iso'].lower()
        require(len(currency) == 3 and currency.isascii() and currency.isalpha() and currency != 'cad', "Invalid foreign currency")
        amounts = {offer: int(row[offer + '_reference_other_account_amount_minor']) for offer in ANCHORS}
        require(all(v > 0 for v in amounts.values()), "Invalid reference amount")
        require(currency not in result or result[currency] == amounts, "Conflicting country amounts")
        result[currency] = amounts
    require(len(result) == 33, "Unexpected count of currencies in versioned matrix")
    return result


class StripeTest:
    def __init__(self, key):
        require(key.startswith(('sk_test_', 'rk_test_')), 'Only a Stripe TEST credential is allowed')
        self.key = key

    def request(self, path, fields=None, *, post=False, idempotency=None):
        data = urlencode(fields or {}, doseq=True).encode('ascii')
        url = 'https://api.stripe.com/v1/' + path
        headers = {'Authorization': 'Bearer ' + self.key}
        if post:
            headers['Content-Type'] = 'application/x-www-form-urlencoded'
            require(bool(idempotency), 'Idempotency key required')
            headers['Idempotency-Key'] = idempotency
        elif data:
            url += '?' + data.decode('ascii')
        try:
            with urlopen(Request(url, data=data if post else None, headers=headers), timeout=30) as res:
                return json.load(res)
        except HTTPError as exc:
            raise ValueError(f'Stripe returned HTTP {exc.code}; response intentionally omitted') from None
        except URLError:
            raise ValueError('Stripe network unavailable') from None

    def prices(self, fields):
        # Include archived lookup-key matches too: never reuse an archived ID.
        query = dict(fields, limit=100)
        while True:
            page = self.request('prices', query)
            yield from page['data']
            if not page['has_more']:
                return
            require(bool(page['data']), 'Invalid Stripe pagination')
            query['starting_after'] = page['data'][-1]['id']


def matches(price, *, currency, amount, interval, product, tax_behavior):
    recurring = price.get('recurring') or {}
    return (price.get('livemode') is False and price.get('active') is True
            and price.get('currency') == currency and price.get('unit_amount') == amount
            and price.get('product') == product and recurring.get('interval') == interval
            and recurring.get('interval_count') == 1 and recurring.get('usage_type') == 'licensed'
            and price.get('billing_scheme') == 'per_unit' and price.get('tax_behavior') == tax_behavior)


def sync(api, matrix, apply=False):
    require(api.request('account').get('id') == ACCOUNT, 'Wrong Stripe account; no prices changed')
    anchors = {}
    for offer, (price_id, amount) in ANCHORS.items():
        price = api.request('prices/' + price_id)
        tax = price.get('tax_behavior')
        require(tax in ('inclusive', 'exclusive', 'unspecified'), 'Unexpected anchor tax behavior')
        require(matches(price, currency='cad', amount=amount, interval=offer.split(':')[1],
                        product=price.get('product'), tax_behavior=tax), 'CAD anchor mismatch: ' + offer)
        require(isinstance(price.get('product'), str) and price['product'].startswith('prod_'), 'Invalid anchor product')
        # The approved catalogue states prices before tax. Preserve the CAD
        # anchor unchanged, but make new foreign price tax treatment explicit.
        anchors[offer] = (price['product'], 'exclusive')
    require(len({p for p, _ in anchors.values()}) == 3, 'Expected exactly three products')
    for plan in ('base', 'professional', 'enterprise'):
        require(anchors[plan + ':month'][0] == anchors[plan + ':year'][0], 'Product mismatch')

    # Inventory everything first; fail on an ambiguous existing lookup key.
    pending, existing = [], {}
    for currency, amounts in sorted(matrix.items()):
        for offer, amount in amounts.items():
            plan, interval = offer.split(':')
            product, tax = anchors[offer]
            lookup = f'avenqo_master_{VERSION}_{plan}_{interval}_{currency}'
            expected = dict(currency=currency, amount=amount, interval=interval, product=product, tax_behavior=tax)
            tagged = list(api.prices({'lookup_keys[]': lookup}))
            require(len(tagged) <= 1, 'Ambiguous lookup key: ' + lookup)
            if tagged:
                require(matches(tagged[0], **expected), 'Existing lookup key conflicts: ' + lookup)
                existing[(currency, offer)] = (tagged[0]['id'], expected)
                continue
            # Avoid duplicates from earlier provisioning without a lookup key.
            exact = [p for p in api.prices({'product': product, 'currency': currency, 'active': 'true', 'type': 'recurring'}) if matches(p, **expected)]
            require(len(exact) <= 1, 'Ambiguous existing prices: ' + lookup)
            if exact:
                existing[(currency, offer)] = (exact[0]['id'], expected)
            else:
                pending.append((currency, offer, lookup, expected))

    if not apply:
        return {'mode': 'dry-run', 'currencies': len(matrix), 'existing': len(existing), 'missing': len(pending)}

    for currency, offer, lookup, expected in pending:
        form = {'currency': currency, 'unit_amount': expected['amount'], 'product': expected['product'],
                'recurring[interval]': expected['interval'], 'recurring[interval_count]': 1,
                'recurring[usage_type]': 'licensed', 'tax_behavior': expected['tax_behavior'],
                'lookup_key': lookup, 'metadata[avenqo_catalog_version]': VERSION}
        created = api.request('prices', form, post=True, idempotency=lookup)
        require(matches(created, **expected), 'Created price mismatch: ' + lookup)
        existing[(currency, offer)] = (created['id'], expected)

    # Read every ID independently using the actual account before emitting mapping.
    mapping = {}
    seen = set()
    for (currency, offer), (price_id, expected) in sorted(existing.items()):
        require(price_id not in seen and price_id.startswith('price_'), 'Duplicate/invalid price ID')
        seen.add(price_id)
        require(matches(api.request('prices/' + price_id), **expected), 'Final readback mismatch: ' + offer)
        mapping.setdefault(currency.upper(), {})[offer] = {'price_id': price_id, 'amount_minor': expected['amount']}
    require(len(mapping) == len(matrix) and all(set(row) == set(ANCHORS) for row in mapping.values()), 'Incomplete mapping')
    return {'mode': 'applied', 'currencies': len(mapping), 'created': len(pending), 'verified': len(seen), 'mapping': mapping}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--matrix', required=True)
    parser.add_argument('--apply', action='store_true', help='Create missing immutable TEST prices only')
    parser.add_argument('--output', type=Path, help='Write verified mapping to a new file; not a Railway variable update')
    args = parser.parse_args()
    require(os.environ.get('RAILWAY_ENVIRONMENT_NAME') == 'sandbox', 'Explicit Railway Sandbox context required')
    require(not args.apply or args.output is not None, '--apply requires --output')
    require(not args.output or not args.output.exists(), 'Output already exists; choose a new file')
    require(Path(args.matrix).is_file(), 'Versioned billing matrix missing from deployment image')
    result = sync(StripeTest(os.environ.get('STRIPE_SECRET_KEY', '')), read_matrix(args.matrix), args.apply)
    mapping = result.pop('mapping', None)
    if mapping is not None:
        with args.output.open('x', encoding='utf-8') as f:
            json.dump(mapping, f, indent=2, sort_keys=True)
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError) as exc:
        # Never echo raw provider responses or credential values.
        if isinstance(exc, ValueError):
            raise SystemExit(str(exc)) from None
        raise SystemExit('Provisioning stopped: invalid input or unavailable output') from None
