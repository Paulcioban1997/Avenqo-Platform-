import { describe, expect, it } from "vitest";
import { regionQueryUrl } from "../src/lib/i18n/locale-context";

describe("explicit international selection URL", () => {
  it("removes the stale language alias and persists the selected country without disturbing other parameters", () => {
    const old = "https://sandbox.avenqo.ca/pricing?lang=tr&locale=tr&campaign=qa#plans";
    const romanian = regionQueryUrl(old, { lang: "ro" });
    const chosen = regionQueryUrl(romanian.href, { country: "RO" });
    expect(chosen.searchParams.get("lang")).toBe("ro");
    expect(chosen.searchParams.get("locale")).toBeNull();
    expect(chosen.searchParams.get("country")).toBe("RO");
    expect(chosen.searchParams.get("campaign")).toBe("qa");
    expect(chosen.hash).toBe("#plans");
    expect(regionQueryUrl(chosen.href, { country: "CA" }).searchParams.get("lang")).toBe("ro");
  });
});
