# Master local currency — implementation checkpoint

Candidate follows merged #327. This is a draft; **not a release or commercial certification**.

- The 49 onboarding country codes map to 43 currencies. The country's legal/billing eligibility is distinct from language.
- Existing CAD anchors and legacy Stripe price identifiers stay untouched. New foreign tariffs require a complete six-offer configuration in STRIPE_MASTER_LOCAL_PLAN_PRICES, each using a distinct immutable Stripe Price ID and provider minor-unit amount; no inferred exchange rate.
- GET /api/v1/billing/plans?country=US validates the six configured prices against Stripe before exposing local amounts. Missing/mismatching tariffs return local_price_available=false, not an invented converted tariff. Ordinary /plans preserves CAD reference behavior.
- Explicit registration billing_country locks the billing country and currency for new Master accounts; older accounts retain the existing CAD behavior. Checkout, card-first trial and plan changes use the locked currency, and foreign amounts are verified against Stripe before a payment flow.
- Missing work before merge: verify country-specific presentment availability and rate provenance, configure and test foreign prices exclusively in Stripe TEST, connect the header country selection and all pricing/signup/onboarding/billing/Flutter views to the exact tariff endpoint, audit invoice conversion and tax/settlement handling, verify provider webhooks and renewals, certify margin. No LIVE transaction or tariff modification.
- Full CI and hosted acceptance are required. No local test claim: the Windows executor remains unavailable during this checkpoint.

### Web candidate (not deployed)
- Explicit marketing country selection persists independently from language; choosing a regional language selects its default country, then the country can be changed independently.
- Pricing and registration show foreign amounts only from a complete provider-verified country quote. Unavailable offers are not silently converted or payable in CAD. Canadian anchor values remain unchanged.
- New foreign registrations carry the ISO billing country and the server freezes billing currency through onboarding. Authenticated subscription and checkout read the server lock and refuse unavailable quotes; plan and interval from server take precedence over old browser intent.
- Quote path is rate-limited; tests cover stale asynchronous responses and persistence. Final CI and hosted end-to-end acceptance remain mandatory.
- Pending: Flutter and all invoice/payment amount presentation including zero-decimal currencies, server binding of checkout to the exact quote, provider country/currency availability, approved currency pricing and profitability, actual Stripe TEST lifecycle, 44-language interface checks, and production release gate. No Stripe LIVE test or production promotion occurred.
