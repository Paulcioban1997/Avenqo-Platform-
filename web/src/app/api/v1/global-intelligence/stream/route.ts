import type { NextRequest } from "next/server";
import { resolveAvenqoApiOrigin } from "@/lib/avenqo-api-base";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

function forwardHeaders(request: NextRequest): Headers {
  const headers = new Headers();
  for (const name of [
    "authorization",
    "cookie",
    "accept",
    "accept-language",
    "last-event-id",
    "x-active-company-id",
  ]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  if (!headers.has("accept")) {
    headers.set("accept", "text/event-stream");
  }
  return headers;
}

export async function GET(request: NextRequest): Promise<Response> {
  const origin = resolveAvenqoApiOrigin();
  const target = `${origin}/api/v1/global-intelligence/stream${request.nextUrl.search}`;

  const upstream = await fetch(target, {
    method: "GET",
    headers: forwardHeaders(request),
    cache: "no-store",
    signal: request.signal,
  });

  return new Response(upstream.body, {
    status: upstream.status,
    headers: {
      "Content-Type": upstream.headers.get("content-type") || "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no",
      "Content-Encoding": "identity",
    },
  });
}
