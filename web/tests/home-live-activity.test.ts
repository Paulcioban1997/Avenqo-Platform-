import { expect, it } from "vitest";
import { readHomeLiveSnapshot } from "@/lib/workspace/home-live-activity";

it("rejects unauthorized snapshots, simulated and historical events, and duplicate events", () => {
  const event = { id: "e1", event_type: "PaymentReceived", occurred_at: "2026-12-28T00:00:00Z", source_mode: "webhook_api", provenance: "connector" };
  const payload = { company_id: "c1", actor_user_id: "u1", recent_events: [
    event, event, {...event, id: "e2", source_mode: "file_import"},
    {...event, id: "e3", provenance: "dataset:file"}, {...event, id: "e4", provenance: "live_demo"},
    {...event, id: "e5", occurred_at: "not a date"},
  ] };
  expect(readHomeLiveSnapshot(payload,"c2","u1")).toBeNull();
  expect(readHomeLiveSnapshot(payload,"c1","u2")).toBeNull();
  expect(readHomeLiveSnapshot(payload,"c1","u1")?.recent_events).toEqual([event]);
});
