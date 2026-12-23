import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DataQualityExplainer, QualityBadge, normalizeScore } from "@/components/connections/data-quality-explainer";
import { LOCALES } from "@/lib/i18n/locales";
import {
  QUALITY_COPY,
  QUALITY_COPY_KEYS,
  QUALITY_COPY_PLACEHOLDERS,
  formatQualityCopy,
  qualityCopyFor,
} from "@/lib/i18n/quality-copy";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const EXPLANATION = {
  headline: 100,
  historical: true,
  scores: {
    quality: {
      key: "quality",
      value: 100,
      level: "excellent",
      applicable: true,
      affects_headline: true,
      components: [
        { code: "completeness", value: 100 },
        { code: "validity", value: 100 },
      ],
      reasons: [{ code: "no_issue", params: {} }, { code: "historical_not_penalised", params: { days: 1441 } }],
    },
    completeness: {
      key: "completeness",
      value: 100,
      level: "excellent",
      applicable: true,
      affects_headline: true,
      components: [],
      reasons: [{ code: "excluded_nulls", params: { n: 1234 } }],
    },
    coverage: {
      key: "coverage",
      value: 66.7,
      level: "fair",
      applicable: true,
      affects_headline: false,
      components: [{ code: "schema_coverage", value: 50 }],
      reasons: [{ code: "schema_gap", params: { fields: ["amount", "order_date"] } }],
    },
    freshness: {
      key: "freshness",
      value: 15,
      level: "poor",
      applicable: true,
      affects_headline: false,
      components: [],
      reasons: [{ code: "age_days", params: { days: 1441, date: "2017-12-30" } }],
    },
  },
};

describe("quality copy", () => {
  it("covers every key in all 44 locales with their placeholders", () => {
    expect(LOCALES).toHaveLength(44);
    for (const { code } of LOCALES) {
      const copy = QUALITY_COPY[code];
      expect(copy, code).toBeDefined();
      for (const key of QUALITY_COPY_KEYS) {
        expect(typeof copy[key], `${code}.${key}`).toBe("string");
        expect(copy[key].trim().length, `${code}.${key}`).toBeGreaterThan(0);
      }
      for (const [key, placeholders] of Object.entries(QUALITY_COPY_PLACEHOLDERS)) {
        for (const placeholder of placeholders ?? []) {
          expect(copy[key as keyof typeof copy], `${code}.${key}`).toContain(placeholder);
        }
      }
    }
  });

  it("translates beyond English for non-English locales", () => {
    const english = QUALITY_COPY.en;
    const english_like = new Set(["en", "en-GB"]);
    for (const { code } of LOCALES) {
      if (english_like.has(code)) continue;
      expect(QUALITY_COPY[code].title, code).not.toBe(english.title);
      expect(QUALITY_COPY[code]["reason.no_issue"], code).not.toBe(english["reason.no_issue"]);
    }
  });

  it("formats parameters with the locale", () => {
    expect(formatQualityCopy("{n} rows", { n: 1234 }, "en")).toBe("1,234 rows");
    expect(formatQualityCopy("{fields}", { fields: ["a", "b"] }, "en")).toBe("a, b");
    expect(formatQualityCopy("{missing}", {}, "en")).toBe("{missing}");
    expect(qualityCopyFor("xx").title).toBe(QUALITY_COPY.en.title);
  });
});

describe("QualityBadge", () => {
  it("never invents a 100 % score when no score exists", () => {
    const copy = qualityCopyFor("fr");
    render(<QualityBadge score={undefined} locale="fr" copy={copy} />);
    expect(screen.getByText(copy.notComputed)).toBeInTheDocument();
    expect(screen.queryByText(/100/)).toBeNull();
  });

  it("renders stored 0..1 and 0..100 scores", () => {
    expect(normalizeScore(0.2)).toBe(20);
    expect(normalizeScore(87.4)).toBe(87);
    expect(normalizeScore(null)).toBeNull();
    render(<QualityBadge score={0.2} locale="en" copy={qualityCopyFor("en")} />);
    expect(screen.getByText(/20/)).toBeInTheDocument();
  });
});

describe("DataQualityExplainer", () => {
  function stub(envelope: Record<string, unknown>) {
    const request = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith("/quality/recompute") && init?.method === "POST") {
        return Response.json({ status: "updated" });
      }
      return Response.json(envelope);
    });
    vi.stubGlobal("fetch", request);
    return request;
  }

  it("explains the four scores separately in the user's locale", async () => {
    stub({
      dataset_id: "d1",
      source: "persisted",
      stored_score: 100,
      recompute_recommended: false,
      explanation: EXPLANATION,
    });
    render(<DataQualityExplainer datasetId="d1" locale="fr" />);
    const copy = qualityCopyFor("fr");
    fireEvent.click(screen.getByRole("button", { name: copy.details }));
    const panel = await screen.findByTestId("quality-explainer");
    await waitFor(() => expect(panel.querySelectorAll("section")).toHaveLength(4));
    for (const key of ["quality", "completeness", "coverage", "freshness"] as const) {
      expect(panel.querySelector(`[data-score="${key}"]`)).not.toBeNull();
    }
    expect(panel.textContent).toContain(copy["score.freshness"]);
    expect(panel.textContent).toContain(copy["reason.no_issue"]);
    expect(panel.textContent).toContain("amount, order_date");
    expect(panel.textContent).toContain(copy.informational);
    expect(panel.textContent).toContain(copy.counts);
    expect(panel.textContent).not.toContain("reason.");
    expect(screen.queryByText(copy["action.recompute"])).toBeNull();
  });

  it("offers a recompute for outdated stored scores and reloads afterwards", async () => {
    const request = stub({
      dataset_id: "d1",
      source: "live",
      stored_score: 20,
      recompute_recommended: true,
      explanation: EXPLANATION,
    });
    const onRecomputed = vi.fn();
    render(<DataQualityExplainer datasetId="d1" locale="en" onRecomputed={onRecomputed} />);
    fireEvent.click(screen.getByRole("button", { name: qualityCopyFor("en").details }));
    const button = await screen.findByRole("button", { name: qualityCopyFor("en")["action.recompute"] });
    fireEvent.click(button);
    await waitFor(() => expect(onRecomputed).toHaveBeenCalled());
    expect(
      request.mock.calls.some(([url, init]) => String(url).endsWith("/d1/quality/recompute") && init?.method === "POST"),
    ).toBe(true);
  });
});
