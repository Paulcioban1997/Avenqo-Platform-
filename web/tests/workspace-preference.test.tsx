import { Activity } from "react";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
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

it("retains filters across Activity suspension when storage writes fail", async () => {
  localStorage.setItem("history", JSON.stringify("old"));
  const write = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("Storage denied"); });
  function Filter() {
    const [value, setValue] = useWorkspacePreference("history", "all", isPreferenceString);
    return <input aria-label="Period" value={value} onChange={event => setValue(event.target.value)} />;
  }
  try {
    const { rerender } = render(<Activity mode="visible"><Filter /></Activity>);
    await waitFor(() => expect(screen.getByLabelText("Period")).toHaveValue("old"));
    fireEvent.change(screen.getByLabelText("Period"), { target: { value: "quarter" } });
    rerender(<Activity mode="hidden"><Filter /></Activity>);
    rerender(<Activity mode="visible"><Filter /></Activity>);
    expect(screen.getByLabelText("Period")).toHaveValue("quarter");
  } finally { write.mockRestore(); }
});
