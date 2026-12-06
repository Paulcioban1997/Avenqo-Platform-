"use client";

import { usePathname } from "next/navigation";
import { useSession } from "@/lib/session-context";
import { PlatformConsole } from "./platform-console";

const publicPaths = new Set(["/", "/login", "/register", "/signup", "/forgot-password", "/reset-password", "/pricing", "/contact", "/privacy", "/terms", "/docs", "/trust", "/join", "/confirm-email"]);

/** Prevent tenant page hooks from mounting for a platform identity. */
export function PlatformBoundary({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const session = useSession();
  if (publicPaths.has(pathname) || pathname.startsWith("/modules/") || pathname.startsWith("/docs/")) return children;
  if (session.loading && !session.identity) return <p role="status" className="p-6">Chargement… / Loading…</p>;
  if (session.identity?.user.is_platform_admin) return <PlatformConsole/>;
  return children;
}
