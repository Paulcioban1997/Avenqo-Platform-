"use client";
import { createContext, useContext, useMemo, useState, type ReactNode } from "react";

export type DataMode = "global" | "history" | "live";
type Mode = DataMode | null;
const Context = createContext<{ mode: Mode; setMode: (mode: Mode) => void } | null>(null);
export function IntelligenceModeProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<Mode>(null);
  const value = useMemo(() => ({ mode, setMode }), [mode]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}
export const useIntelligenceMode = () => useContext(Context);

export const DATA_MODES: readonly DataMode[] = ["global", "live", "history"];

export function isDataMode(value: unknown): value is DataMode {
  return typeof value === "string" && (DATA_MODES as readonly string[]).includes(value);
}

/** Deep link to one data mode of a workspace page; the query value is the technical id. */
export function dataModeHref(path: "/dashboard" | "/accounting", mode: DataMode): string {
  return `${path}?mode=${mode}`;
}
