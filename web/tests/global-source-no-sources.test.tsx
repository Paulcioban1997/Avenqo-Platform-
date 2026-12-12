import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { GlobalSourceSelector } from "@/components/shell/global-source-selector";

vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("@/lib/session-context", () => ({
  useSession: () => ({
    loading: false,
    sourceContext: { state: "NO_SOURCES", source_type: "none", source_id: null, sources: [] },
    sourceChoices: [],
    sourceSelectionState: "confirmed",
    sourceError: null,
    reload: vi.fn(),
  }),
}));

it("labels a company without any source as having no active source, not as an unavailable analysis", () => {
  render(<GlobalSourceSelector />);
  const trigger = screen.getByRole("button", { expanded: false });
  expect(trigger).toHaveTextContent("Aucune source active");
  expect(trigger).not.toHaveTextContent(/analyse n’est pas disponible/i);
});
