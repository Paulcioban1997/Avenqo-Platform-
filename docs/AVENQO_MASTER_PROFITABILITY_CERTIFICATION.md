# AVENQO Master — Commercial Profitability & Economic Analysis

> **Date:** 2026-12-29  
> **Catalog version:** `master_2026_12_28` (`payments/master_catalog.py`)  
> **Status:** **MATHEMATICAL & PARTIAL-MEASURED MODEL — NOT FINAL INVOICED CERTIFICATION**  
> No margin below is claimed as audited accounting profit until real production invoices (Railway, Render, Vercel, S3, Telnyx/Retell, Trading market-data commercial license) are separated from other PMC projects (FISQORA, JAVENO, PMC AI Engineering).

---

## 1. Approved CAD Master Tariffs & Target Capacities

| Plan | Monthly CAD | Annual CAD | Modules | Monthly AI Credits | Target Document Storage | Max File | Logical DB Target | Max Import Target | Users |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **Base** | 69,99 $ | 749,99 $ | 2 | 6 500 | 100 Go* | 250 Mo | 2 Go* | 100 Mo* | Unlimited |
| **Professional** | 199,99 $ | 2 149,99 $ | 5 | 25 000 | 300 Go* | 1 Go* | 4 Go* | 250 Mo* | Unlimited |
| **Enterprise** | 449,99 $ | 4 799,99 $ | 11 | 50 000 | 1 To* | 2 Go* | 10 Go* | 500 Mo* | Unlimited |

*\*`CAPACITY_CERTIFIED = False` in `payments/master_catalog.py`. Runtime `data_import_policy.py` keeps the uniform safe 250 MiB import cap until load/concurrency certification at 100/250/500 MB passes. Existing `legacy_2026` subscribers keep their historical pricing and acquired rights unchanged.*

**Cost budget ceilings per company per month (after Stripe 2.9% + 0.30 CAD):**
- **Base (`69,99 CAD`):** Stripe fee `2,33 CAD` → max cost for **70% margin** = `18,67 CAD/mo` · for **85% margin** = `8,17 CAD/mo`.
- **Professional (`199,99 CAD`):** Stripe fee `6,10 CAD` → max cost for **70% margin** = `53,90 CAD/mo` · for **85% margin** = `23,90 CAD/mo`.
- **Enterprise (`449,99 CAD`):** Stripe fee `13,35 CAD` → max cost for **70% margin** = `121,65 CAD/mo` · for **85% margin** = `54,15 CAD/mo`.

---

## 2. Measured AI Provider Costs (Live Sandbox Benchmark — Phase 9.2E)

Source: direct live calls via Avenqo provider adapters (budget capped ≤ $0.50 USD; total spent **$0.0157 USD** ≈ **$0.0218 CAD** at FX `1 / 0.72`).

| Provider / Model | Streaming Business Analysis | Tool Calling | FR / EN / ES | Total Cost (USD) | Notes |
|---|---|---|---|---:|---|
| OpenAI `gpt-5.4-mini` | PASS (TTFT 6 747 ms) | PASS | PASS | $0.000881 | Low cost, fast tok/s |
| OpenAI `gpt-6.2-sol` | PASS (TTFT 409 ms) | PASS | PASS | $0.002576 | Best TTFT |
| Anthropic `claude-haiku-5-5` | PASS @ 800 tok (TTFT 4 592 ms) | PASS | PASS | $0.000358 | Cheapest; empty-stream guard extended |
| Anthropic `claude-sonnet-5-6` | PASS (TTFT 1 632 ms) | PASS | PASS | $0.007138 | High analytical quality |
| Google `gemini-3.5-flash-lite` | PASS (TTFT 1 827 ms) | PASS | PASS | $0.000645 | Strong economical default |
| Google `gemini-3.8-flash` | PASS @ 800 tok (TTFT 3 136 ms) | PASS | PASS | $0.004132 | Hidden reasoning capped at 25% |
| xAI `grok-4.3` | PASS (TTFT 9 851 ms) | PASS | PASS | $0.001371 | Live after xAI credits funded (2026-12-29) |
| xAI `grok-4.7` | PASS (TTFT 12 255 ms) | PASS | PASS | $0.005914 | Live HTTP 200 on both Sandbox & Production |
| xAI `grok-4.20-0309-non-reasoning` | PASS (**TTFT 882 ms**, 148.8 tok/s) | PASS | PASS | $0.001454 | Fast streaming variant verified |

*Updated 2026-12-29 live re-benchmark (4/4 providers active, total spent **$0.0217 USD** ≈ **$0.0302 CAD**): note `claude-haiku-5-5` returned `PARTIAL` (empty stream on `stream_business`), while `claude-sonnet-5-6`, `gpt-5.4-mini`, `gpt-6.2-sol`, `gemini-3.5-flash-lite`, `gemini-3.8-flash`, `grok-4.3`, `grok-4.7` and `grok-4.20-0309-non-reasoning` all passed 100%. Hosted 500 MB streaming dataset import stress test has not yet been executed on Sandbox, so `CAPACITY_CERTIFIED` remains honestly `False`.*

---

## 3. Gross Margin Simulation (10 → 10,000 Companies, Monthly Billing, CAD)

Assumptions (ESTIMATED — replace with separated PMC invoices once tagged):
- Variable unit costs include AI tokens (55%), S3 documents (15%), PostgreSQL (10%), backups (5%), compute (5%), egress (4%), connectors (2%), emails (`0.20 CAD`), support (2%), active user overhead (2%), Voice included (`0 CAD` — billed separately with explicit consent).
- Shared platform overhead (EST.): `220 CAD` (10 co) · `420 CAD` (100 co) · `1 200 CAD` (500 co) · `2 100 CAD` (1 000 co) · `7 800 CAD` (5 000 co) · `14 000 CAD` (10 000 co).
- Stripe processing: `2.9% + 0.30 CAD` (international FX/cross-border adds ~1–2% unless settled in local currency).

| Scale | Scenario | Base (69.99) | Base (+20% stress) | Pro (199.99) | Pro (+20% stress) | Enterprise (449.99) | Ent. (+20% stress) |
|---:|---|---:|---:|---:|---:|---:|---:|
| **10 co** | 50% util | 56.7% | 48.7% | 75.6% | 71.3% | 82.3% | 79.4% |
| **10 co** | 100% util | 49.2% | 39.7% | 66.1% | 59.9% | 73.4% | 68.7% |
| **100 co** | 50% util | **82.1%** | 79.2% | **84.5%** | 82.0% | **86.3%** | 84.1% |
| **100 co** | 100% util | **74.7%** | 70.3% | **75.0%** | 70.6% | **77.4%** | 73.5% |
| **1 000 co** | 50% util | **85.1%** | 82.8% | **85.5%** | 83.3% | **86.7%** | 84.7% |
| **1 000 co** | 100% util | **77.7%** | 73.9% | **76.0%** | 71.9% | **77.9%** | 74.0% |
| **10 000 co** | 50% util | **86.1%** | 84.0% | **85.9%** | 83.7% | **86.9%** | 84.9% |
| **10 000 co** | 100% util | **78.7%** | 75.1% | **76.4%** | 72.3% | **78.0%** | 74.2% |

---

## 4. Open Unmeasured Cost Risks (Honest Gate)

1. **Multi-project billing separation:** Existing Railway/Render/Vercel workspace bills combine AVENQO with FISQORA, JAVENO, and PMC AI Engineering. Tagging by project is required before declaring audited gross margin.
2. **Voice IA telephony:** Telnyx/Retell per-minute and DID costs must remain separately consented and metered (`voice_included = 0` in base plans).
3. **Trading market-data feeds:** Current module uses public Binance/Coinbase endpoints (no brokerage, no investment advice). Redistributing commercial equity/FX feeds requires a separate commercial license.
4. **Object storage at 1 TB (Enterprise):** On Cloudflare R2 / Backblaze B2 (`~$0.015/GB-mo`), 1 TB costs `~$15 USD (~$21 CAD)/mo` — safe inside Enterprise's `121.65 CAD` 70%-margin ceiling. On AWS S3 Standard (`~$0.023/GB-mo`), 1 TB + backup duplication approaches `~$46 USD (~$64 CAD)/mo` — still ≥70% margin, but tighter at 85% target. Use R2/S3-compatible lifecycle tiers (IA/Glacier) before flipping `CAPACITY_CERTIFIED=True`.
5. **Unlimited employee seats:** Zero per-seat fee is viable for light operational roles; monitor heavy AI users via existing company-level AI credit pools and per-agent `max_credits_per_day` caps.
6. **Stripe cross-border FX fees:** Provisioning local prices in 33+ currencies reduces customer friction, but add +1.5%–2% FX conversion fee modeling before commercial LIVE expansion in high-FX territories.
