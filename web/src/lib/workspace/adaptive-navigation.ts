// Recommendations can reorder existing links, but never create or authorize one.
export function workspacePriorities(payload: unknown, companyId: string, userId: string): string[] {
  if (!payload || typeof payload !== "object") return [];
  const data = payload as { company_id?: string; user_id?: string; workspace?: { navigation?: unknown } };
  if (data.company_id !== companyId || data.user_id !== userId || !Array.isArray(data.workspace?.navigation)) return [];
  return [...new Set(data.workspace.navigation.flatMap((row: unknown) => {
    if (!row || typeof row !== "object" || !("href" in row) || typeof row.href !== "string") return [];
    const path = row.href.split("?")[0];
    return /^\/[a-z0-9/-]+$/.test(path) && !path.startsWith("//") ? [path] : [];
  }))];
}

export function orderWorkspaceNavigation<T extends {href: string}>(allowed: T[], priorities: readonly string[]): T[] {
  const fixed = new Map([["/home", 0], ["/dashboard", 1]]);
  const rank = new Map(priorities.map((href, index) => [href, index]));
  const seen = new Set<string>();
  return allowed.filter(({ href }) => {
    if (seen.has(href)) return false;
    seen.add(href);
    return true;
  }).sort((a, b) =>
    ((fixed.get(a.href) ?? Infinity) - (fixed.get(b.href) ?? Infinity)) ||
    ((rank.get(a.href) ?? Infinity) - (rank.get(b.href) ?? Infinity)) || 0
  );
}
