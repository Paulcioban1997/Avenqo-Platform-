import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PlatformBoundary } from "@/components/admin/platform-boundary";

vi.mock("next/navigation", () => ({ usePathname: () => "/accounting" }));
vi.mock("@/lib/session-context", () => ({ useSession: () => ({ loading: false, identity: { user: { is_platform_admin: true } } }) }));
vi.mock("@/components/admin/platform-console", () => ({ PlatformConsole: () => <p>PMC console</p> }));

it("does not mount business page hooks on a direct URL", () => {
  const mounted = vi.fn();
  function PrivatePage() { mounted(); return <p>Customer ledger</p>; }
  render(<PlatformBoundary><PrivatePage/></PlatformBoundary>);
  expect(screen.getByText("PMC console")).toBeInTheDocument();
  expect(screen.queryByText("Customer ledger")).not.toBeInTheDocument();
  expect(mounted).not.toHaveBeenCalled();
});
