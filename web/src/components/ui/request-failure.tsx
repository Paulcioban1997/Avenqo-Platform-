"use client";
import Link from "next/link";
import { ApiRequestError, isModuleInactiveError } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { getApplicationCatalog } from "@/lib/i18n/generated-app-catalogs";

export function RequestFailure({ error, retry }: { error: ApiRequestError; retry: () => void }) {
  const { locale } = useLocale();
  const catalog = getApplicationCatalog(locale);
  const sessionMessage = locale.startsWith("fr")
    ? "Authentification requise. Veuillez vous reconnecter."
    : "Authentication is required. Please sign in again.";
  if (isModuleInactiveError(error)) {
    const fr = locale.startsWith("fr");
    return <div role="status" data-error-category="module_inactive" data-module={error.module} className="rounded-xl border border-amber-300 p-4 space-y-2">
      <p className="font-semibold">{fr ? "Module non activé" : "Module not active"}</p>
      <p>{fr
        ? "Ce module n'est pas activé pour votre entreprise. Activez-le dans la page Modules, selon les limites de votre forfait."
        : "This module is not active for your company. Activate it from the Modules page, within your plan limits."}</p>
      <Link href={error.module ? `/modules/${error.module}` : "/modules"} className="underline">{fr ? "Gérer les modules" : "Manage modules"}</Link>
    </div>;
  }
  const correlation = error.requestId
    ? (locale.startsWith("fr") ? `Référence ${error.requestId}` : `Reference ${error.requestId}`)
    : null;
  return <div role="alert" data-error-category={error.category} className="rounded-xl border border-red-300 p-4 space-x-3">
    <span>{error.publicMessage ?? (error.category === "session_expired" ? sessionMessage : catalog.auth.genericError)}</span>
    {correlation && <span data-correlation-id={error.requestId}>{correlation}</span>}
    {error.category === "session_expired"
      ? <Link href="/login?session_expired=1">{catalog.auth.backToLogin}</Link>
      : <button type="button" onClick={retry}>{catalog.assistant.retry}</button>}
  </div>;
}
