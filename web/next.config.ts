import type { NextConfig } from "next";
import { resolveAvenqoApiOrigin } from "./src/lib/avenqo-api-base";

// Evaluated at build time. Vercel preview inherits Production BACKEND_API_URL
// (api.avenqo.ca); resolveAvenqoApiOrigin() keeps preview/sandbox on Railway.
const backendOrigin = resolveAvenqoApiOrigin();

const nextConfig: NextConfig = {
  experimental: {
    proxyTimeout: 120_000,
  },
  async rewrites() {
    return [
      // Backend FastAPI Gateway — seul rewrite conservé
      // Toutes les routes SaaS sont servies nativement par Next.js App Router
      {
        source: "/api/v1/:path*",
        destination: `${backendOrigin}/api/v1/:path*`,
      },
    ];
  },
  async redirects() {
    return [
      // Redirect permanent : app.avenqo.ca → avenqo.ca (conservation du path + query params)
      {
        source: "/:path*",
        has: [{ type: "host", value: "app.avenqo.ca" }],
        destination: "https://avenqo.ca/:path*",
        permanent: true,
      },
      // Redirect permanent : www.avenqo.ca → avenqo.ca
      {
        source: "/:path*",
        has: [{ type: "host", value: "www.avenqo.ca" }],
        destination: "https://avenqo.ca/:path*",
        permanent: true,
      },
    ];
  },
  async headers() {
    const cspHeader = `
      default-src 'self';
      script-src 'self' 'unsafe-inline' 'unsafe-eval' https:;
      style-src 'self' 'unsafe-inline' https:;
      img-src 'self' blob: data: https:;
      media-src 'self' blob:;
      font-src 'self' data: https:;
      connect-src 'self' https: wss:;
      frame-src 'self' blob: data:;
      object-src 'self' blob:;
      frame-ancestors 'self';
      form-action 'self';
      base-uri 'self';
    `
      .replace(/\s{2,}/g, " ")
      .trim();

    const globalHeaders = [
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "X-Frame-Options", value: "SAMEORIGIN" },
      { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
      { key: "Content-Security-Policy", value: cspHeader },
    ];

    return [
      {
        // Global basic security headers for all routes (public pages are indexable)
        source: "/:path*",
        headers: globalHeaders,
      },
      {
        // Strictly prevent indexing of private SaaS and app routes via HTTP headers
        source: "/:path(security|workspace|dashboard|retail|central-ai|data|integrations|billing|team|settings|admin|crm|api|accounting|marketing|chatbots|automations|voice|ocr|agents|connections)/:subpath*",
        headers: [
          { key: "X-Robots-Tag", value: "noindex, nofollow, noarchive" },
        ],
      },
      {
        // Strictly prevent indexing of root private endpoints
        source: "/:path(security|workspace|dashboard|retail|central-ai|data|integrations|billing|team|settings|admin|onboarding|assistant|connections|support|crm|accounting|marketing|chatbots|automations|voice|ocr|agents)",
        headers: [
          { key: "X-Robots-Tag", value: "noindex, nofollow, noarchive" },
        ],
      },
    ];
  },
};

export default nextConfig;
