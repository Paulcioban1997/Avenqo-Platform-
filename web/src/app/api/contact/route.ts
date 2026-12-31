import { NextRequest, NextResponse } from "next/server";

function backendBaseUrl(): string | null {
  const candidates = [
    process.env.AVENQO_API_URL,
    process.env.BACKEND_API_URL,
    process.env.NEXT_PUBLIC_API_URL,
  ];
  for (const raw of candidates) {
    const clean = (raw || "").trim().replace(/\/+$/, "");
    if (clean.startsWith("http://") || clean.startsWith("https://")) return clean;
  }
  return null;
}

export async function POST(request: NextRequest) {
  try {
    const body = await request.json();
    if (!body || typeof body !== "object" || Array.isArray(body)) {
      return NextResponse.json({ detail: "Invalid request." }, { status: 400 });
    }
    const { name, email, company, phone, need, message, billingPeriod, locale } = body;
    const validText = (value: unknown, max: number) =>
      typeof value === "string" && value.trim().length > 0 && value.length <= max;
    if (
      !validText(name, 200) ||
      !validText(email, 254) ||
      !validText(message, 5000) ||
      !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) ||
      [company, phone, need].some((v) => v != null && (typeof v !== "string" || v.length > 300)) ||
      (billingPeriod != null && billingPeriod !== "month" && billingPeriod !== "year")
    ) {
      return NextResponse.json({ detail: "Invalid contact information." }, { status: 400 });
    }

    const backendUrl = backendBaseUrl();
    if (backendUrl) {
      const upstream = await fetch(`${backendUrl}/api/v1/public/contact`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name,
          email,
          company: company || undefined,
          phone: phone || undefined,
          need: need || undefined,
          message,
          billingPeriod: billingPeriod || undefined,
          locale: typeof locale === "string" ? locale : undefined,
        }),
        cache: "no-store",
      });
      if (upstream.ok) {
        const data = await upstream.json().catch(() => ({ success: true }));
        return NextResponse.json({
          success: true,
          ...(data.reference_id ? { reference_id: data.reference_id } : {}),
        });
      }
    }

    // Direct Resend path when backend URL is not configured or temporarily unreachable.
    const resendApiKey = process.env.RESEND_API_KEY || process.env.EMAIL_API_KEY;
    if (!resendApiKey) {
      return NextResponse.json(
        { detail: "Contact delivery unavailable. Please email info@avenqo.ca." },
        { status: 503 },
      );
    }
    const delivery = await fetch("https://api.resend.com/emails", {
      method: "POST",
      headers: { Authorization: `Bearer ${resendApiKey}`, "Content-Type": "application/json" },
      body: JSON.stringify({
        from: "AVENQO | PMC Solutions AI Inc. <info@avenqo.ca>",
        reply_to: "info@avenqo.ca",
        to: ["paulmircea15@gmail.com", "info@avenqo.ca"],
        subject: "AVENQO — Nouvelle demande commerciale",
        text: `Nom: ${name}\nEmail: ${email}\nEntreprise: ${company || "Non renseignée"}\nTéléphone: ${phone || "Non renseigné"}\nBesoin: ${need || "Général"}\nPériode souhaitée: ${billingPeriod || "Non spécifiée"}\n\nMessage:\n${message}`,
      }),
    });
    if (!delivery.ok) {
      return NextResponse.json(
        { detail: "Contact delivery unavailable. Please email info@avenqo.ca." },
        { status: 502 },
      );
    }
    return NextResponse.json({ success: true });
  } catch {
    return NextResponse.json(
      { detail: "Contact delivery unavailable. Please email info@avenqo.ca." },
      { status: 503 },
    );
  }
}
