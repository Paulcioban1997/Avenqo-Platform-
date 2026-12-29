import { beforeEach, describe, expect, it } from "vitest";
import { readSignupIntent, writeSignupIntent } from "@/lib/signup-intent";

describe("signup intent", () => {
  beforeEach(() => {
    sessionStorage.clear();
  });

  it("keeps plan, yearly interval, language and currency", () => {
    writeSignupIntent({ plan: "base", interval: "year", currency: "CAD", lang: "fr", pack: "credits_6500" });
    expect(readSignupIntent()).toEqual({
      plan: "base",
      interval: "year",
      currency: "CAD",
      lang: "fr",
      pack: "credits_6500",
    });
  });
  it("preserves the independent country selection in a local billing intent", () => {
    writeSignupIntent({ plan: "enterprise", interval: "month", currency: "EUR", country: "FR", lang: "fr-FR", pack: null });
    expect(readSignupIntent()).toMatchObject({ country: "FR", currency: "EUR", lang: "fr-FR", plan: "enterprise" });
  });
});
