"use client";
import { createContext, useContext, useMemo, useState, type ReactNode } from "react";

type Mode = "global" | "history" | "live" | null;
const Context = createContext<{ mode: Mode; setMode: (mode: Mode) => void } | null>(null);
export function IntelligenceModeProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<Mode>(null);
  const value = useMemo(() => ({ mode, setMode }), [mode]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}
export const useIntelligenceMode = () => useContext(Context);
