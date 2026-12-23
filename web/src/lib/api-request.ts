import { getAuthHeaders } from "./api-headers";

export type ApiFailure = "session_expired" | "unauthorized" | "tenant_unresolved" | "subscription_error" | "backend_error" | "timeout";

export class ApiRequestError extends Error {
  constructor(
    public category: ApiFailure,
    public status?: number,
    public publicMessage?: string,
    public code?: string,
    public module?: string,
    public requestId?: string,
  ) {
    super(publicMessage ?? category);
  }
}

function newRequestId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `req-${Date.now().toString(16)}-${Math.random().toString(16).slice(2)}`;
}

function readRequestId(response: Response | null, fallback: string): string {
  const headers = response?.headers;
  if (!headers || typeof headers.get !== "function") return fallback;
  return headers.get("X-Request-ID") || headers.get("x-request-id") || fallback;
}

export function isModuleInactiveError(error: unknown, module?: string): boolean {
  if (!(error instanceof ApiRequestError) || error.status !== 403) return false;
  if (error.code !== "module_inactive" && error.code !== "MODULE_NOT_ENTITLED") return false;
  return module === undefined || error.module === module;
}

type RefreshOutcome = "recovered" | "expired" | "unavailable" | "superseded";

// A terminal authentication rejection belongs to the current browser session,
// not to each individual API request. Keep it latched until a new login or an
// authenticated identity check succeeds, and do not retry an outage in a loop.
let refreshInFlight: Promise<RefreshOutcome> | null = null;
let recoveryGeneration = 0;
let refreshRevision = 0;
let refreshRejected = false;
let expiredNotified = false;
let retryAfter = 0;

export function resetBrowserSessionRecovery(): void {
  recoveryGeneration++;
  refreshRevision = 0;
  refreshRejected = false;
  expiredNotified = false;
  retryAfter = 0;
  refreshInFlight = null;
}

function refreshBrowserSession(generation: number, revision: number): Promise<RefreshOutcome> {
  if (typeof window === "undefined") return Promise.resolve("expired");
  if (generation !== recoveryGeneration) return Promise.resolve("superseded");
  if (refreshRejected) return Promise.resolve("expired");
  // Another request already renewed the cookie while this request was in flight.
  if (revision !== refreshRevision) return Promise.resolve("recovered");
  if (retryAfter > Date.now()) return Promise.resolve("unavailable");
  if (refreshInFlight) return refreshInFlight;
  const task: Promise<RefreshOutcome> = fetch("/api/auth/refresh", {
    method: "POST",
    credentials: "include",
    cache: "no-store",
    headers: { "X-Requested-With": "avenqo-web" },
    signal: AbortSignal.timeout(15_000),
  }).then((response): RefreshOutcome => {
    if (generation !== recoveryGeneration) return "superseded";
    if (response.ok) {
      refreshRevision++;
      return "recovered";
    }
    if (response.status === 401 || response.status === 403) {
      refreshRejected = true;
      return "expired";
    }
    retryAfter = Date.now() + 5_000;
    return "unavailable";
  }).catch((): RefreshOutcome => {
    if (generation !== recoveryGeneration) return "superseded";
    retryAfter = Date.now() + 5_000;
    return "unavailable";
  }).finally(() => {
    if (refreshInFlight === task) refreshInFlight = null;
  });
  refreshInFlight = task;
  return task;
}

export async function apiFetch(input: string, init: RequestInit = {}, allowRefresh = true): Promise<Response> {
  const generation = recoveryGeneration;
  const revision = refreshRevision;
  const headers = new Headers(getAuthHeaders());
  new Headers(init.headers).forEach((value, key) => headers.set(key, value));
  if (typeof init.body === "string" && !headers.has("content-type")) {
    headers.set("content-type", "application/json");
  }
  const deadline = AbortSignal.timeout(input.includes("/ai/") ? 100_000 : 30_000);
  const requestId = headers.get("X-Request-ID") || newRequestId();
  headers.set("X-Request-ID", requestId);
  try {
    const response = await fetch(input, {
      ...init, headers, credentials: "include", cache: "no-store",
      signal: init.signal ? AbortSignal.any([init.signal, deadline]) : deadline,
    });
    if (!response.ok) {
      if (
        response.status === 401
        && allowRefresh
        && typeof window !== "undefined"
        && !input.includes("/auth/refresh")
      ) {
        const outcome = await refreshBrowserSession(generation, revision);
        if (outcome === "unavailable") {
          throw new ApiRequestError("backend_error", 503, undefined, undefined, undefined, requestId);
        }
        if (outcome === "recovered" && generation === recoveryGeneration) return apiFetch(input, init, false);
      }
      const category: ApiFailure = response.status === 401 ? "session_expired"
        : response.status === 403 ? "unauthorized"
        : response.status === 402 ? "subscription_error"
        : "backend_error";
      if (response.status === 401 && typeof window !== "undefined" && generation === recoveryGeneration && !expiredNotified) {
        expiredNotified = true;
        window.dispatchEvent(new Event("avenqo:session-expired"));
      }
      const payload = await response.json().catch(() => null);
      let message: string | undefined = undefined;
      if (Array.isArray(payload?.error?.details) && payload.error.details.length > 0) {
        message = payload.error.details
          .map((item: any) => {
            const loc = Array.isArray(item.loc) ? item.loc.filter((p: any) => p !== "body").join(".") : "";
            return loc ? `${loc}: ${item.msg}` : item.msg;
          })
          .filter(Boolean)
          .join(" | ");
      } else if (typeof payload?.error?.message === "string") {
        message = payload.error.message;
      } else if (typeof payload?.detail === "string") {
        message = payload.detail;
      } else if (Array.isArray(payload?.detail)) {
        message = payload.detail
          .map((item: any) => {
            const loc = Array.isArray(item.loc) ? item.loc.filter((p: any) => p !== "body").join(".") : "";
            return loc ? `${loc}: ${item.msg}` : item.msg;
          })
          .filter(Boolean)
          .join(" | ");
      } else if (typeof payload?.message === "string") {
        message = payload.message;
      }
      const code = typeof payload?.error?.code === "string" ? payload.error.code : undefined;
      const detailModule = payload?.error?.details?.module ?? payload?.detail?.module;
      throw new ApiRequestError(
        category,
        response.status,
        message,
        code,
        typeof detailModule === "string" ? detailModule : undefined,
        readRequestId(response, requestId),
      );
    }
    // An authoritative identity response also covers a fresh login in another tab.
    if (generation === recoveryGeneration && (refreshRejected || expiredNotified) && ["/api/v1/auth/me", "/api/auth/me"].includes(input.split(/[?#]/, 1)[0])) {
      resetBrowserSessionRecovery();
    }
    return response;
  } catch (error) {
    if (error instanceof ApiRequestError) throw error;
    throw new ApiRequestError(
      deadline.aborted ? "timeout" : "backend_error",
      undefined,
      undefined,
      undefined,
      undefined,
      requestId,
    );
  }
}
