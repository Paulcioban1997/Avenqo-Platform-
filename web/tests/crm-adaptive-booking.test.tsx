import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { NewAppointmentModal } from "@/components/crm/new-appointment-modal";
import { LocaleProvider } from "@/lib/i18n/locale-context";
import { getAppTranslations } from "@/lib/i18n/app-dictionary";

vi.mock("@/lib/api-headers", () => ({ getAuthHeaders: () => ({}) }));
vi.mock("@/lib/api-request", () => ({ apiFetch: (...args: unknown[]) => api(...args) }));
const api = vi.fn(async (...args: unknown[]) => {
  const [url, options] = args as [string, RequestInit | undefined];
  if (url.endsWith("/appointments/context")) return Response.json({
    timezone: "Asia/Tokyo", fields: [{key:"party_size",kind:"integer",fr:"Nombre de personnes",en:"Number of guests"}],
  });
  if (url.includes("/clients?")) return Response.json([{id:"client",first_name:"QA",last_name:"Guest"}]);
  if (url.endsWith("/calendar/connection")) return Response.json({});
  if (options?.method === "PUT") return Response.json({id:"booking"});
  return Response.json([]);
});

it("edits a sector field using company wall time and preserves unrelated metadata server-side", async () => {
  const onSuccess = vi.fn();
  render(<LocaleProvider><NewAppointmentModal isOpen onClose={vi.fn()} onSuccess={onSuccess}
    t={getAppTranslations("en")} initialAppointment={{
      id:"booking", client_id:"client",client_name:"QA Guest",title:"Reservation",
      start_time:"2030-01-07T15:00:00Z",end_time:"2030-01-07T16:00:00Z",
      duration_minutes:60, status:"confirmed",price:0,industry_data:{party_size:4,other:"preserve"},
    }} /></LocaleProvider>);
  const input = await screen.findByRole("spinbutton", {name:/Number of guests|Nombre de personnes/});
  expect(input).toHaveValue(4);
  fireEvent.change(input,{target:{value:"6"}});
  expect(screen.getByText("Asia/Tokyo")).toBeInTheDocument();
  fireEvent.submit(input.closest("form")!);
  await waitFor(() => expect(onSuccess).toHaveBeenCalledOnce());
  const request = api.mock.calls.find(call => (call[1] as RequestInit)?.method === "PUT")!;
  const payload = JSON.parse((request[1] as RequestInit).body as string);
  expect(payload.start_time).toBe("2030-01-08T00:00:00");
  expect(payload.industry_data).toEqual({party_size:6});
  expect(payload).not.toHaveProperty("client_id");
  expect(payload).not.toHaveProperty("end_time");
});
