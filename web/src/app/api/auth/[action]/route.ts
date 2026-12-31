import { NextRequest, NextResponse } from "next/server";
import { resolveAvenqoApiBase } from "@/lib/avenqo-api-base";

const API_BASE_URL = resolveAvenqoApiBase();

function traceHeaders() {
  return {
    "X-Request-ID": crypto.randomUUID(),
    "X-Avenqo-Backend-Origin": new URL(API_BASE_URL).origin,
  };
}

const ALLOWED_ACTIONS = new Set([
  "login",
  "register",
  "refresh",
  "logout",
  "me",
  "forgot-password",
  "reset-password",
  "verify-email",
  "resend-verification",
  "correct-unverified-email",
  "accept-invitation",
]);

const ACTION_UPSTREAM_MAP: Record<string, string> = {
  login: "/auth/login",
  register: "/auth/register",
  refresh: "/auth/refresh",
  logout: "/auth/logout",
  me: "/auth/me",
  "forgot-password": "/auth/password/forgot",
  "reset-password": "/auth/password/reset",
  "verify-email": "/auth/verify-email",
  "resend-verification": "/auth/resend-verification",
  "correct-unverified-email": "/auth/correct-unverified-email",
  "accept-invitation": "/workspace/invitations/accept",
};

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ action: string }> },
) {
  const { action } = await context.params;

  if (!ALLOWED_ACTIONS.has(action)) {
    return NextResponse.json({ detail: "Auth action not found." }, { status: 404 });
  }

  try {
    const trace = traceHeaders();
    const body = await request.text();
    const headers: Record<string, string> = {
      "Content-Type": request.headers.get("content-type") ?? "application/json",
      Accept: "application/json",
      "X-Request-ID": trace["X-Request-ID"],
    };
    const acceptLanguage =
      request.headers.get("accept-language") ??
      request.cookies.get("avenqo-locale")?.value;
    if (acceptLanguage) headers["Accept-Language"] = acceptLanguage;
    const incomingCookie = request.headers.get("cookie");
    if (incomingCookie) headers["Cookie"] = incomingCookie;
    const secFetchSite = request.headers.get("sec-fetch-site");
    if (secFetchSite) headers["Sec-Fetch-Site"] = secFetchSite;
    const csrfToken = request.headers.get("x-csrf-token");
    if (csrfToken) headers["X-CSRF-Token"] = csrfToken;
    const clientIp = request.headers.get("x-forwarded-for")?.split(",")[0]?.trim()
      || request.headers.get("x-real-ip")?.trim()
      || "";
    const proxySecret = process.env.AVENQO_BFF_CLIENT_IP_SECRET?.trim() || "";
    if (proxySecret && clientIp && clientIp.length <= 64 && /^[0-9A-Fa-f:.]+$/.test(clientIp)) {
      headers["X-Avenqo-Client-IP"] = clientIp;
      headers["X-Avenqo-Proxy-Secret"] = proxySecret;
    }
    const authHeader = request.headers.get("authorization");
    if (authHeader) headers["Authorization"] = authHeader;
    const token = request.cookies.get("avenqo_access_token")?.value;
    if (token && !headers["Authorization"]) {
      headers["Authorization"] = `Bearer ${token}`;
    }

    const upstreamPath = ACTION_UPSTREAM_MAP[action] || `/auth/${action}`;
    const upstream = await fetch(`${API_BASE_URL}${upstreamPath}`, {
      method: "POST",
      headers,
      body: body || undefined,
      cache: "no-store",
      signal: AbortSignal.timeout(15_000),
    });

    const responseBody = await upstream.text();
    const responseHeaders = new Headers();
    responseHeaders.set("Content-Type", upstream.headers.get("content-type") ?? "application/json");
    Object.entries(trace).forEach(([name, value]) => responseHeaders.set(name, value));

    const response = new NextResponse(responseBody, {
      status: upstream.status,
      headers: responseHeaders,
    });

    // Relayer tous les Set-Cookie de FastAPI vers le navigateur
    const setCookies = upstream.headers.getSetCookie
      ? upstream.headers.getSetCookie()
      : [upstream.headers.get("set-cookie")].filter(Boolean) as string[];

    for (const cookie of setCookies) {
      response.headers.append("set-cookie", cookie);
    }

    // Défense en profondeur : si FastAPI a renvoyé les tokens en JSON, définir directement les cookies HttpOnly sur NextResponse
    const isSecure = process.env.NODE_ENV === "production" || process.env.ENVIRONMENT === "staging" || process.env.VERCEL_ENV !== "development";
    if ((upstream.status === 200 || upstream.status === 201) && (action === "login" || action === "refresh" || action === "verify-email" || action === "accept-invitation")) {
      try {
        const parsed = JSON.parse(responseBody);
        if (parsed.access_token) {
          response.cookies.set({
            name: "avenqo_access_token",
            value: parsed.access_token,
            httpOnly: true,
            secure: isSecure,
            sameSite: "lax",
            path: "/",
            maxAge: 30 * 60,
          });
        }
        if (parsed.refresh_token) {
          response.cookies.set({
            name: "avenqo_refresh_token",
            value: parsed.refresh_token,
            httpOnly: true,
            secure: isSecure,
            sameSite: "lax",
            path: "/",
            maxAge: 30 * 86400,
          });
        }
        const csrfVal = parsed.csrf_token || crypto.randomUUID();
        response.cookies.set({
          name: "avenqo_csrf",
          value: csrfVal,
          httpOnly: false,
          secure: isSecure,
          sameSite: "lax",
          path: "/",
          maxAge: 30 * 86400,
        });
      } catch {
        // Ignorer erreur parse JSON
      }
    } else if (action === "logout") {
      response.cookies.delete("avenqo_access_token");
      response.cookies.delete("avenqo_refresh_token");
      response.cookies.delete("avenqo_csrf");
    }

    return response;
  } catch (error) {
    console.error("Avenqo auth proxy unavailable", {action, error_class: error instanceof Error ? error.name : "UnknownError"});
    return NextResponse.json(
      { detail: "Le service Avenqo est temporairement indisponible." },
      { status: 503 },
    );
  }
}

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ action: string }> },
) {
  const { action } = await context.params;

  if (action !== "me") {
    return NextResponse.json({ detail: "Auth action not found." }, { status: 404 });
  }

  try {
    const trace = traceHeaders();
    const headers: Record<string, string> = {
      Accept: "application/json",
      "X-Request-ID": trace["X-Request-ID"],
    };
    const incomingCookie = request.headers.get("cookie");
    if (incomingCookie) headers["Cookie"] = incomingCookie;
    const authHeader = request.headers.get("authorization");
    if (authHeader) headers["Authorization"] = authHeader;
    const token = request.cookies.get("avenqo_access_token")?.value;
    if (token && !headers["Authorization"]) {
      headers["Authorization"] = `Bearer ${token}`;
    }

    const upstream = await fetch(`${API_BASE_URL}/auth/me`, {
      method: "GET",
      headers,
      cache: "no-store",
      signal: AbortSignal.timeout(15_000),
    });

    const responseBody = await upstream.text();
    return new NextResponse(responseBody, {
      status: upstream.status,
      headers: {
        ...trace,
        "Content-Type": upstream.headers.get("content-type") ?? "application/json",
      },
    });
  } catch (error) {
    console.error("Avenqo auth proxy failed for me", error);
    return NextResponse.json(
      { detail: "Le service Avenqo est temporairement indisponible." },
      { status: 503 },
    );
  }
}

