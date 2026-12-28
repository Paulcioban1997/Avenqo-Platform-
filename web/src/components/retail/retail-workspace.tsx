"use client";

import { useEffect, useState } from "react";
import { RetailIntelligenceView } from "./retail-intelligence-view";
import { RequestFailure } from "@/components/ui/request-failure";
import { useSession } from "@/lib/session-context";
import { useLocale } from "@/lib/i18n/locale-context";
import { getApplicationCatalog } from "@/lib/i18n/generated-app-catalogs";
import { ApiRequestError, apiFetch } from "@/lib/api-request";

// Remount on tenant or identity changes. No commercial data requests run until
// the server has verified both the user's permissions and the tenant's module.
export function RetailWorkspace() {
  const { identity, reload } = useSession();
  if (!identity) return null;
  const canRead = identity.user.permissions?.includes("retail:read") ?? false;
  const scope = JSON.stringify([identity.company.id, identity.user.id, canRead]);
  return <RetailAccess key={scope} canRead={canRead} tenantName={identity.company.name} reload={reload} />;
}

function RetailAccess({ canRead, tenantName, reload }: { canRead: boolean; tenantName: string; reload: () => Promise<unknown> }) {
  const { locale } = useLocale();
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ attempt: number; error: ApiRequestError | null } | null>(null);

  useEffect(() => {
    if (!canRead) return;
    const abort = new AbortController();
    void apiFetch("/api/v1/retail/status", { signal: abort.signal }).then(
      () => { if (!abort.signal.aborted) setResult({ attempt, error: null }); },
      (error: unknown) => {
        if (!abort.signal.aborted) setResult({ attempt, error: error instanceof ApiRequestError ? error : new ApiRequestError("backend_error") });
      },
    );
    return () => abort.abort();
  }, [attempt, canRead]);

  if (!canRead) return <RequestFailure error={new ApiRequestError("unauthorized", 403)} retry={() => { void reload(); }} />;
  if (!result || result.attempt !== attempt) return <div role="status">{getApplicationCatalog(locale).company.connectionsLoading}</div>;
  if (result.error) return <RequestFailure error={result.error} retry={() => setAttempt((n) => n + 1)} />;
  return <RetailIntelligenceView tenantName={tenantName} />;
}
