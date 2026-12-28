import { NextRequest, NextResponse } from "next/server";

export async function POST(request: NextRequest) {
  try {
    const body = await request.json();
    if (!body || typeof body !== "object" || Array.isArray(body)) {
      return NextResponse.json({ detail: "Invalid request." }, { status: 400 });
    }
    const { name, email, company, phone, need, message, billingPeriod } = body;
    const validText = (value: unknown, max: number) => typeof value === "string" && value.trim().length > 0 && value.length <= max;
    if (!validText(name, 200) || !validText(email, 254) || !validText(message, 5000) ||
        !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) ||
        [company, phone, need].some(value => value != null && (typeof value !== "string" || value.length > 300)) ||
        (billingPeriod != null && billingPeriod !== "month" && billingPeriod !== "year")) {
      return NextResponse.json({ detail: "Invalid contact information." }, { status: 400 });
    }

    const resendApiKey = process.env.RESEND_API_KEY || process.env.EMAIL_API_KEY;
    const recipientEmail = process.env.AVENQO_OWNER_NOTIFICATION_EMAIL || process.env.NOTIFICATION_EMAIL || "info@avenqo.ca";
    if (!resendApiKey) {
      return NextResponse.json({ detail: "Contact delivery unavailable. Please email info@avenqo.ca." }, { status: 503 });
    }

    const delivery = await fetch("https://api.resend.com/emails", {
      method: "POST",
      headers: { Authorization: `Bearer ${resendApiKey}`, "Content-Type": "application/json" },
      body: JSON.stringify({
        from: "Avenqo Leads <noreply@avenqo.ca>",
        to: [recipientEmail],
        subject: "Nouvelle demande commerciale AVENQO",
        text: `Nom: ${name}\nEmail: ${email}\nEntreprise: ${company || "Non renseignée"}\nTéléphone: ${phone || "Non renseigné"}\nBesoin: ${need || "Général"}\nPériode souhaitée: ${billingPeriod || "Non spécifiée"}\n\nMessage:\n${message}`,
      }),
    });
    if (!delivery.ok) {
      console.error("Contact email provider rejected request", delivery.status);
      return NextResponse.json({ detail: "Contact delivery unavailable. Please email info@avenqo.ca." }, { status: 502 });
    }
    return NextResponse.json({ success: true });
  } catch {
    return NextResponse.json({ detail: "Contact delivery unavailable. Please email info@avenqo.ca." }, { status: 503 });
  }
}
