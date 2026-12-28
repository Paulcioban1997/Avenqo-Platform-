import { expect, it } from "vitest";
import { orderWorkspaceNavigation, workspacePriorities } from "@/lib/workspace/adaptive-navigation";

it("reorders only authorized routes and rejects another user's or tenant's profile", () => {
  const response = { company_id: "c1", user_id: "u1", workspace: { navigation: [
    { href: "/crm?tab=appointments" }, { href: "/admin" }, { href: "//evil.test" }, { href: "/crm" },
  ] } };
  expect(workspacePriorities(response, "c2", "u1")).toEqual([]);
  expect(workspacePriorities(response, "c1", "u2")).toEqual([]);
  const priorities = workspacePriorities(response, "c1", "u1");
  expect(priorities).toEqual(["/crm", "/admin"]);
  const allowed = [{href: "/home"}, {href: "/accounting"}, {href: "/crm"}];
  expect(orderWorkspaceNavigation(allowed, priorities).map(x => x.href)).toEqual(["/home", "/crm", "/accounting"]);
  expect(allowed.map(x => x.href)).toEqual(["/home", "/accounting", "/crm"]);
});

it("pins home and dashboard before adaptive recommendations, without adding permissions or duplicates", () => {
  const allowed = [{href: "/crm"}, {href: "/dashboard"}, {href: "/home"}, {href: "/crm"}, {href: "/accounting"}];
  expect(orderWorkspaceNavigation(allowed, ["/crm", "/accounting", "/dashboard"]).map(x => x.href))
    .toEqual(["/home", "/dashboard", "/crm", "/accounting"]);
  expect(orderWorkspaceNavigation([{href: "/crm"}], ["/home", "/dashboard"]).map(x => x.href)).toEqual(["/crm"]);
});
