import { NextRequest, NextResponse } from "next/server";
import { resolveAvenqoApiBase, resolveAvenqoApiOrigin } from "@/lib/avenqo-api-base";

export const dynamic = "force-dynamic";

// The public OAuth callback stays on Railway. Complete the transaction on the
// initiating origin, where the browser's HttpOnly/Lax binding cookie exists.
// Authorization codes are single-use; never log them or follow upstream redirects.
export async function GET(request: NextRequest) {
  const sandboxHosts = new Set(["sandbox.avenqo.ca", "avenqo-sandbox-web.onrender.com"]);
  const sandboxApi = resolveAvenqoApiOrigin() === "https://avenqo-platform-sandbox.up.railway.app";
  const incoming = request.nextUrl;
  const internal = ["0.0.0.0", "127.0.0.1", "localhost", "[::]"].includes(incoming.hostname);
  // Render/Next may expose the bind address instead of the browser origin.
  // Accept only exact known Sandbox hosts from proxy headers; never construct
  // an external redirect from an arbitrary forwarded host.
  const publicHost = [request.headers.get("x-forwarded-host"), request.headers.get("host")]
    .find(host => host !== null && sandboxHosts.has(host.toLowerCase()));
  const origin = internal
    ? (sandboxApi && publicHost ? `https://${publicHost.toLowerCase()}` : null)
    : incoming.origin;
  const destination = origin ? new URL("/crm?tab=connections", origin) : null;
  const binding = request.cookies.get("avenqo_oauth_bind")?.value;
  const code = request.nextUrl.searchParams.get("code");
  const state = request.nextUrl.searchParams.get("state");
  let connected = false;
  if (destination && origin && binding && /^[a-f0-9]{64}$/.test(binding) && code && code.length < 4096 && state && state.length < 8192) {
    const upstream = new URL(`${resolveAvenqoApiBase()}/crm/calendar/google/callback`);
    upstream.searchParams.set("code", code);
    upstream.searchParams.set("state", state);
    try {
      const response = await fetch(upstream, {
        headers: { Cookie: `avenqo_oauth_bind=${binding}`, "X-Avenqo-Calendar-Relay": "1" },
        redirect: "manual", cache: "no-store", signal: AbortSignal.timeout(45_000),
      });
      const location = response.headers.get("location");
      // No arbitrary redirects, backend cookies, JWTs or provider credentials
      // are propagated to the browser. The signed state is checked upstream.
      if (response.status === 303 && location) {
        const target = new URL(location);
        const flag = target.searchParams.get("calendar_oauth");
        connected = target.origin === origin && target.pathname === "/crm"
          && target.searchParams.get("tab") === "connections"
          && (flag === "connected" || (!sandboxApi && flag === null
            && target.searchParams.get("integration") === "google_calendar"));
      }
    } catch { /* Deliberately omit the request URL/code from diagnostics. */ }
  }
  destination?.searchParams.set("calendar_oauth", connected ? "connected" : "failed");
  // Relative fallback stays on the browser origin and fails closed if the
  // reverse proxy does not supply a recognized public host.
  const result = new NextResponse(null, {
    status: 303,
    headers: { Location: destination?.toString() ?? "/crm?tab=connections&calendar_oauth=failed" },
  });
  result.headers.set("Cache-Control", "no-store");
  result.headers.set("Referrer-Policy", "no-referrer");
  result.cookies.set("avenqo_oauth_bind", "", { path: "/api/v1/crm/calendar", maxAge: 0, httpOnly: true, secure: true, sameSite: "lax" });
  return result;
}
