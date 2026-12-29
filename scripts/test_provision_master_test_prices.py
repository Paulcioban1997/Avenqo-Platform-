import unittest
from pathlib import Path
from provision_master_test_prices import ACCOUNT, ANCHORS, StripeTest, read_matrix, sync


def price(id, currency, amount, product, interval, **extra):
    return dict(id=id, currency=currency, unit_amount=amount, product=product,
        livemode=False, active=True, billing_scheme='per_unit', tax_behavior='unspecified',
        recurring={'interval': interval, 'interval_count': 1, 'usage_type': 'licensed'}, **extra)


class FakeStripe:
    def __init__(self, account=ACCOUNT):
        self.account = account
        self.rows = {id: price(id, 'cad', amount, 'prod_' + offer.split(':')[0], offer.split(':')[1])
                     for offer, (id, amount) in ANCHORS.items()}
        self.writes = 0

    def request(self, path, fields=None, *, post=False, idempotency=None):
        if path == 'account':
            return {'id': self.account}
        if not post:
            return self.rows[path.split('/')[-1]]
        self.writes += 1
        id = 'price_fake_' + str(self.writes)
        p = price(id, fields['currency'], fields['unit_amount'], fields['product'], fields['recurring[interval]'], lookup_key=fields['lookup_key'])
        p['tax_behavior'] = fields['tax_behavior']
        self.rows[id] = p
        return p

    def prices(self, fields):
        if 'lookup_keys[]' in fields:
            return [p for p in self.rows.values() if p.get('lookup_key') == fields['lookup_keys[]']]
        return [p for p in self.rows.values() if p['product'] == fields['product'] and p['currency'] == fields['currency'] and p['active']]


class TestProvision(unittest.TestCase):
    def setUp(self):
        local = Path(__file__).with_name('AVENQO_MASTER_INTERNATIONAL_BILLING_MATRIX.csv')
        self.matrix = read_matrix(local if local.exists() else Path(__file__).resolve().parents[1] / 'docs' / local.name)

    def test_matrix(self):
        self.assertEqual(len(self.matrix), 33)
        self.assertEqual(self.matrix['try']['base:month'], 251763)
        self.assertNotIn('cad', self.matrix)
        self.assertTrue(all(set(row) == set(ANCHORS) for row in self.matrix.values()))

    def test_dry_run_no_changes(self):
        api = FakeStripe()
        self.assertEqual(sync(api, self.matrix), dict(mode='dry-run', currencies=33, existing=0, missing=198))
        self.assertEqual(api.writes, 0)

    def test_wrong_account_is_refused_before_write(self):
        api = FakeStripe('acct_other')
        with self.assertRaisesRegex(ValueError, 'Wrong Stripe account'):
            sync(api, self.matrix, apply=True)
        self.assertEqual(api.writes, 0)

    def test_live_key_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'Only a Stripe TEST credential'):
            StripeTest('sk_live_dummy')

    def test_incorrect_anchor_is_refused(self):
        api = FakeStripe()
        api.rows[ANCHORS['base:month'][0]]['unit_amount'] += 1
        with self.assertRaisesRegex(ValueError, 'CAD anchor mismatch'):
            sync(api, self.matrix, apply=True)
        self.assertEqual(api.writes, 0)

    def test_create_and_retry_idempotency(self):
        api = FakeStripe()
        first = sync(api, self.matrix, apply=True)
        self.assertEqual(first['created'], 198)
        self.assertEqual(first['verified'], 198)
        self.assertEqual(len(first['mapping']), 33)
        second = sync(api, self.matrix, apply=True)
        self.assertEqual(second['created'], 0)
        self.assertEqual(first['mapping'], second['mapping'])
        self.assertEqual(api.writes, 198)

    def test_lookup_key_conflict_is_refused_before_writes(self):
        api = FakeStripe()
        api.rows['price_conflict'] = price('price_conflict','try',1,'prod_base','month',lookup_key='avenqo_master_20261229_base_month_try')
        with self.assertRaisesRegex(ValueError,'Existing lookup key conflicts'):
            sync(api, self.matrix, apply=True)
        self.assertEqual(api.writes, 0)


if __name__ == '__main__':
    unittest.main()
