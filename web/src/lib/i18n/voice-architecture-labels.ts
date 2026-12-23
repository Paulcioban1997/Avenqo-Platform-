import { globalV3Text } from "./global-v3-copy";

/** The only Voice execution architectures. Technical ids stay unchanged. */
export const VOICE_ARCHITECTURE_MODES = [
  "architecture_a_s2s",
  "architecture_b_modular",
  "hybrid_realtime_central",
] as const;

export type VoiceArchitectureModeId = (typeof VOICE_ARCHITECTURE_MODES)[number];

const LABELS: Record<VoiceArchitectureModeId, readonly [string, string]> = {
  architecture_a_s2s: ["Architecture parole à parole", "Speech-to-speech architecture"],
  architecture_b_modular: ["Pipeline vocal modulaire", "Modular voice pipeline"],
  hybrid_realtime_central: ["Voix temps réel hybride", "Hybrid realtime voice"],
};

export function voiceArchitectureLabel(locale: string, mode: VoiceArchitectureModeId): string {
  const [french, english] = LABELS[mode];
  return globalV3Text(locale, french, english);
}
