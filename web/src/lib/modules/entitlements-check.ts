"use client";

import { apiFetch } from "@/lib/api-request";

let cachedKeys: Set<string> | null = null;
let cachedAt = 0;
let inflight: Promise<Set<string> | null> | null = null;
const TTL_MS = 15_000;

export function clearEntitlementsCache() {
  cachedKeys = null;
  cachedAt = 0;
}

export async function fetchActiveModuleKeys(): Promise<Set<string> | null> {
  const now = Date.now();
  if (cachedKeys && now - cachedAt < TTL_MS) return cachedKeys;
  if (inflight) return inflight;
  inflight = apiFetch("/api/v1/modules/entitlements")
    .then(async (res) => {
      if (!res.ok) return null;
      const json = await res.json();
      const raw = Array.isArray(json?.active_modules) ? json.active_modules : [];
      const set = new Set<string>(raw.map((k: unknown) => String(k).toLowerCase()));
      cachedKeys = set;
      cachedAt = Date.now();
      return set;
    })
    .catch(() => null)
    .finally(() => {
      inflight = null;
    });
  return inflight;
}

export async function isAnyModuleActive(keys: string[]): Promise<boolean> {
  const active = await fetchActiveModuleKeys();
  if (!active) return true; // Defer to backend guard if entitlements endpoint unreachable
  return keys.some((k) => active.has(k.toLowerCase()));
}
