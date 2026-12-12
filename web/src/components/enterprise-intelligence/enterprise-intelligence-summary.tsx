"use client";

// TEMPORARY STUB behind the contracted export. The Enterprise Intelligence worker
// (branch cursor/enterprise-intelligence-premium-0945) ships the real self-fetching block at this exact path.
// Remove this file in favour of theirs when that branch is merged. It shows no figures.
import Link from "next/link";
import { useLocale } from "@/lib/i18n/locale-context";
import { premiumCopy } from "@/components/premium/premium-copy";

export function EnterpriseIntelligenceSummary() {
  const { locale } = useLocale();
  return (
    <div data-testid="enterprise-intelligence-summary-stub" className="text-xs text-(--pw-muted)">
      <p>{premiumCopy(locale).eiStubBody}</p>
      <Link href="/enterprise-intelligence" className="mt-2 inline-block font-semibold text-(--pw-accent) hover:underline">Enterprise Intelligence</Link>
    </div>
  );
}
