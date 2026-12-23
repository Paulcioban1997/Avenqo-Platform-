# AVENQO company branding

Onboarding branding, logo, and brand color already exist. This V3 pass did not change Stripe, prices, or production branding.

Company identity and branding pages are reachable while the workspace remains gated: `/onboarding/company`, `/onboarding/design`, `/onboarding/preview`. Preview shows dashes and “aucune donnée client inventée”. Branding upload rejects `text/plain` and oversized PNG (`test_s24_branding_upload_rejects_plain_text`).

Company `preferred_language` remains the tenant default for users who have not saved an employee locale. The language picker saves the employee locale and does not rewrite the company language.

Local screenshots: `/opt/cursor/artifacts/avenqo-v3-ui/03-onboarding-company.png`, `04-onboarding-design.png`, `05-onboarding-preview.png`.
