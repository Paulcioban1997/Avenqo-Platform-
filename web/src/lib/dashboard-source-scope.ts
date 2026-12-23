export interface DashboardSourceScope {
  mode: string;
  code?: string | null;
  is_consolidated?: boolean;
  label_fr?: string | null;
  label_en?: string | null;
  source_type?: string | null;
  source_id?: string | null;
  source_name?: string | null;
  dataset_ids?: string[];
}

export interface SelectedSourceContext {
  state?: string | null;
  source_type: string | null;
  source_id: string | null;
}

const CONCRETE_SOURCE_TYPES = new Set(["dataset", "connector"]);

/**
 * True when a dashboard response was computed for the source the user currently has selected.
 * Unknown or unconfirmed selections never reject a response.
 */
export function dashboardMatchesSelection(
  scope: DashboardSourceScope | null | undefined,
  selection: SelectedSourceContext | null | undefined,
): boolean {
  if (!scope || !selection || selection.state !== "READY" || !selection.source_type) return true;
  const selectedType = selection.source_type;
  if (selectedType === "all") return scope.mode === "all";
  if (!CONCRETE_SOURCE_TYPES.has(selectedType)) return true;
  if (scope.mode !== "single") return false;
  if (!scope.source_type || !CONCRETE_SOURCE_TYPES.has(scope.source_type)) return true;
  if (scope.source_type !== selectedType) return false;
  if (!scope.source_id || !selection.source_id) return true;
  return String(scope.source_id) === String(selection.source_id);
}
