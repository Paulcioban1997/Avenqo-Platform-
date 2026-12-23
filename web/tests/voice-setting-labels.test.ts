import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { LOCALES } from "../src/lib/i18n/locales";
import { VOICE_ARCHITECTURE_MODES, voiceArchitectureLabel } from "../src/lib/i18n/voice-architecture-labels";

const SETTING_LABELS = [
  "Ultra-Low Latency Voice",
  "Adaptive AI Router",
  "Company Knowledge Brain",
  "Revenue Growth Copilot",
  "Employee Performance Coach",
  "Omnichannel Memory",
  "Live Multilingual Assistant",
  "Smart Human Handoff",
  "Self-Healing Voice",
  "Voice ROI Analytics",
  "Voice Premium Capabilities",
  "Enable all",
  "Disable all",
  "Speech-to-speech architecture",
  "Modular voice pipeline",
  "Hybrid realtime voice",
] as const;

describe("Voice setting labels", () => {
  it("keeps architecture labels to A, B, and hybrid in all 44 locales", () => {
    expect(VOICE_ARCHITECTURE_MODES).toEqual([
      "architecture_a_s2s",
      "architecture_b_modular",
      "hybrid_realtime_central",
    ]);
    const catalog = JSON.parse(
      readFileSync(resolve(process.cwd(), "../shared/locales/global_v3.json"), "utf8"),
    ) as Record<string, Record<string, string>>;
    expect(Object.keys(catalog)).toHaveLength(44);
    for (const locale of LOCALES) {
      for (const key of SETTING_LABELS) {
        const value = catalog[locale.code]?.[key];
        expect(value?.trim(), `${locale.code}:${key}`).toBeTruthy();
        if (!locale.code.startsWith("en")) {
          expect(value, `${locale.code}:${key}`).not.toBe(key);
        }
      }
      for (const mode of VOICE_ARCHITECTURE_MODES) {
        expect(voiceArchitectureLabel(locale.code, mode).trim()).not.toBe("");
      }
    }
  });
});
