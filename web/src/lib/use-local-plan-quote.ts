"use client";

import { useEffect, useState } from "react";
import { billingCountry, parseCountryQuote, type VerifiedCountryQuote } from "./master-local-prices";

/** Reject stale responses when the user changes countries mid-request. */
export function useLocalPlanQuote(countryCode: string | null | undefined) {
  const [result, setResult] = useState<{country: string; quote: VerifiedCountryQuote | null} | null>(null);
  const country = billingCountry(countryCode || "");
  const code = country?.code;
  useEffect(() => {
    if (!code) return;
    const chosen = billingCountry(code);
    if (!chosen) return;
    const controller = new AbortController();
    setResult(null);
    fetch(`/api/v1/billing/plans?country=${encodeURIComponent(code)}`, { signal: controller.signal, cache: "no-store" })
      .then(async response => response.ok ? parseCountryQuote(await response.json(), chosen) : null)
      .then(quote => { if (!controller.signal.aborted) setResult({ country: code, quote }); })
      .catch(() => { if (!controller.signal.aborted) setResult({ country: code, quote: null }); });
    return () => controller.abort();
  }, [code]);
  return { quote: result?.country === code ? result?.quote ?? null : null, pending: Boolean(code && result?.country !== code) };
}
