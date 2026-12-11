"use client";

import Link from "next/link";
import { LockKeyhole } from "lucide-react";
import { AppShell } from "@/components/shell/app-shell";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";

export default function AdminPage() {
  const { locale } = useLocale();
  const t = (french: string, english: string) => globalV3Text(locale, french, english);
  return (
    <AppShell>
      <section role="alert" className="mx-auto mt-6 max-w-xl rounded-2xl border border-slate-200 bg-white p-6 text-center shadow-sm dark:border-white/10 dark:bg-[#0b192a]">
        <div className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-slate-100 text-slate-600 dark:bg-white/[0.06] dark:text-slate-300">
          <LockKeyhole size={22} />
        </div>
        <h1 className="mt-4 text-lg font-semibold">{t("Accès réservé à l’administration plateforme", "Platform administration only")}</h1>
        <p className="mt-2 text-sm leading-6 text-slate-600 dark:text-slate-300">
          {t(
            "Cet espace est réservé à l’équipe AVENQO. Votre compte d’entreprise garde l’accès complet à votre propre espace de travail.",
            "This space is reserved for the AVENQO team. Your company account keeps full access to its own workspace.",
          )}
        </p>
        <Link href="/dashboard" className="mt-5 inline-flex min-h-11 items-center justify-center rounded-xl bg-blue-600 px-5 text-sm font-semibold text-white hover:bg-blue-500">
          {t("Retour au tableau de bord", "Back to dashboard")}
        </Link>
      </section>
    </AppShell>
  );
}
