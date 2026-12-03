import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, expect, it } from "vitest";
import { isPreferenceString, useWorkspacePreference } from "@/lib/use-workspace-preference";

beforeEach(() => localStorage.clear());
it("persists each view independently and isolates company/user preference keys", async () => {
  const { result, rerender } = renderHook(({ scope }) => useWorkspacePreference(scope, "all", isPreferenceString), { initialProps: { scope: "company-a:user-a:history" } });
  act(() => result.current[1]("quarter"));
  rerender({ scope: "company-a:user-a:live" });
  await waitFor(() => expect(result.current[0]).toBe("all"));
  act(() => result.current[1]("today"));
  rerender({ scope: "company-b:user-a:history" });
  expect(result.current[0]).toBe("all");
  rerender({ scope: "company-a:user-a:history" });
  await waitFor(() => expect(result.current[0]).toBe("quarter"));
});
