"use client";

import type { ReactNode } from "react";
import { useLocale } from "@/lib/i18n/locale-context";

/** Do not mount the signup form or initialize its draft until the requested
 * language and billing country have been resolved from the URL/storage. */
export function SignupRegionGate({ children }: { children: ReactNode }) {
  const { regionReady } = useLocale();
  if (!regionReady) {
    return <main aria-busy="true" className="min-h-screen bg-slate-50 dark:bg-[#020816]" />;
  }
  return <>{children}</>;
}
