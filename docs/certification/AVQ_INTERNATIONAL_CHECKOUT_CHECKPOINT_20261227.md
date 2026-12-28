# AVENQO — international checkout checkpoint (Sandbox candidate only)

Base: PR #323 be4bffbfb9358514a67fa94b9e5ee75107af2845, followed by release gate 46d8eeb26561f80d5e9ad51dfc2acefcf86aa600.
This is an implementation checkpoint, not release certification. No deployment, branch promotion, live Stripe calls, real payment or external marketing delivery.

## Evidence
- Backend: 52 passing tests across sandbox billing repair, Stripe SDK price shape and sandbox trial checkout. Stripe requests use mocks.
- Web: 46 passing Vitest checks, including rendered checkout in all 44 configured locales with all six independent consents initially unchecked, four mandatory and two optional, and correct request payload.
- TypeScript: global Web noEmit exit 0.
- New Test setup Checkout omits a hard-coded payment method list; Stripe handles eligibility. Subscription is created only from verified Test SetupIntent, cancel_at_period_end=true and a seven-day trial. Existing legacy checkout behavior and prices are unchanged.
- Existing authenticated checkout (step index 7 of 8 after account creation) now requires explicit versioned consent before creating the Stripe setup session. Existing RBAC and signed-contract dependency retained. Consent events use the existing tenant-scoped audit model; revision is for the consent text, not a legal approval of linked documents.
- The marketing choices are recorded only; no messages are sent. Marketing withdrawal/settings, proof of exact legal document content/version, country-specific legal capacity and localized legal document validation still require implementation/review. No eligibility policy changed without that review.

## Remaining / NOT_RUN
- Full final CI, live Sandbox Stripe TEST proof (Visa, Link, eligible wallets, other card brands, 3DS, clocks, actual confirmation/expiry/payment failure/recovery).
- Merchant settings, eligible recurring payment-method configuration and platform-native store requirements must be verified before release. No assumption that Google Pay / Apple Pay / Link appears on every device or is eligible for setup mode.
- UX legal review of all translations, full international onboarding and functional parity, 9.2E/9.3/9.3C outstanding scope, load testing and provider certification.
- CrowdStrike remains BLOCKED; Production NO-GO.
