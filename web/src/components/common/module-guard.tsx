"use client";

import { useEffect, useState } from "react";
import { ApiRequestError, apiFetch, isModuleInactiveError } from "@/lib/api-request";
import { isAnyModuleActive } from "@/lib/modules/entitlements-check";
import { RequestFailure } from "@/components/ui/request-failure";

/**
 * Checks tenant entitlements first to avoid spurious 403 probe requests when a
 * module is clearly inactive, then probes the module-gated endpoint so the
 * server-side entitlement remains authoritative.
 */
export function ModuleGuard({ module, probe, children }: { module: string; probe: string; children: React.ReactNode }) {
  const [inactive, setInactive] = useState<ApiRequestError | null>(null);
  useEffect(() => {
    const abort = new AbortController();
    setInactive(null);
    void isAnyModuleActive([module]).then((active) => {
      if (abort.signal.aborted) return;
      if (!active) {
        setInactive(new ApiRequestError("unauthorized", 403, undefined, "MODULE_NOT_ENTITLED", module));
        return;
      }
      void apiFetch(probe, { signal: abort.signal }).catch((error) => {
        if (!abort.signal.aborted && isModuleInactiveError(error, module)) setInactive(error);
      });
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
