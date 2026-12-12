"use client";

import { useEffect, useState } from "react";
import { ApiRequestError, apiFetch, isModuleInactiveError } from "@/lib/api-request";
import { RequestFailure } from "@/components/ui/request-failure";

/**
 * Probes a module-gated endpoint and shows the module-inactive state instead of the
 * module page when the company has not activated it (server-side entitlement is authoritative).
 */
export function ModuleGuard({ module, probe, children }: { module: string; probe: string; children: React.ReactNode }) {
  const [inactive, setInactive] = useState<ApiRequestError | null>(null);
  useEffect(() => {
    const abort = new AbortController();
    setInactive(null);
    void apiFetch(probe, { signal: abort.signal }).catch((error) => {
      if (!abort.signal.aborted && isModuleInactiveError(error, module)) setInactive(error);
    });
    return () => abort.abort();
  }, [module, probe]);
  if (inactive) {
    return (
      <div className="max-w-3xl mx-auto py-8">
        <RequestFailure error={inactive} retry={() => setInactive(null)} />
      </div>
    );
  }
  return <>{children}</>;
}
