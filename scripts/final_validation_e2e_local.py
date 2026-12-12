"""Final validation: dataset, module and isolation journeys against a LOCAL stack.

Runs over HTTP against the stack seeded by ``final_validation_seed_local.py``
(real PostgreSQL, API connected as ``avenqo_app``). Refuses any non-local API.
Every dataset KPI is recomputed independently from the fixture CSV with pandas
and compared to what the API returns; nothing is invented.

    SEED_API_BASE=http://127.0.0.1:8100/api/v1 SEED_PASSWORD=... SEED_OUT=/tmp/stack/seed-output.json \
        python scripts/final_validation_e2e_local.py [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from uuid import uuid4

import httpx
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "data_quality"
API = os.environ.get("SEED_API_BASE", "")
PASSWORD = os.environ.get("SEED_PASSWORD", "")
SEED = json.loads(Path(os.environ.get("SEED_OUT", "/tmp/stack/seed-output.json")).read_text())
PROBE_MARKER = "ISOLATION-PROBE-MARKER-7f3a91"

results: list[dict] = []


def check(name: str, ok: bool, detail: object = "") -> bool:
    results.append({"check": name, "status": "PASS" if ok else "FAIL", "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + (f" :: {detail}" if detail != "" else ""))
    return ok


def note(name: str, detail: object) -> None:
    results.append({"check": name, "status": "NOTE", "detail": detail})
    print(f"NOTE {name} :: {detail}")


class Api:
    _tokens: dict[str, str] = {}

    def __init__(self, email: str) -> None:
        self.http = httpx.Client(base_url=API, timeout=180)
        if email not in self._tokens:
            response = self.http.post("/auth/login", json={"email": email, "password": PASSWORD})
            response.raise_for_status()
            self._tokens[email] = response.json()["access_token"]
        self.headers = {"Authorization": "Bearer " + self._tokens[email]}

    def request(self, method: str, path: str, **kwargs) -> httpx.Response:
        return self.http.request(method, path, headers=self.headers, **kwargs)

    def get(self, path: str, **kwargs) -> httpx.Response:
        return self.request("GET", path, **kwargs)


def kpi_map(dashboard: dict) -> dict[str, object]:
    values: dict[str, object] = {}
    for item in dashboard.get("kpis", []):
        metric = item.get("metric") or {}
        values[item["key"]] = item.get("value") if item.get("value") is not None else metric.get("value")
    for item in dashboard.get("visible_kpis", []):
        values.setdefault(item["key"], item.get("value"))
    return values


def datasets_superstore() -> None:
    api = Api(SEED["superstore"]["email"])
    frame = pd.read_csv(FIXTURES / "Superstore-utf8.csv")
    dashboard = api.get("/dashboard").json()
    values = kpi_map(dashboard)
    check("superstore.kpi.revenue_equals_csv_sum", abs(float(values["revenue"]) - round(float(frame["Sales"].sum()), 2)) < 0.01, f"api={values['revenue']} csv={frame['Sales'].sum():.2f}")
    check("superstore.kpi.orders_equals_distinct_order_id", int(values["orders"]) == frame["Order ID"].nunique(), f"api={values['orders']} csv={frame['Order ID'].nunique()}")
    check("superstore.kpi.customers_equals_distinct_customer_id", int(values["customers"]) == frame["Customer ID"].nunique(), f"api={values['customers']} csv={frame['Customer ID'].nunique()}")
    expected_aov = round(float(frame["Sales"].sum()) / frame["Order ID"].nunique(), 2)
    check("superstore.kpi.average_order_value", abs(float(values["average_order_value"]) - expected_aov) < 0.02, f"api={values['average_order_value']} csv={expected_aov}")
    dataset_id = SEED["superstore"]["dataset_id"]
    quality = api.get(f"/datasets/{dataset_id}/quality").json()
    pillars = quality["explanation"]
    check("superstore.quality.engine_v2_stored_100", quality["stored_score"] == 100.0 and pillars["engine_version"] == "quality-v2", f"stored={quality['stored_score']} status={pillars['status']}")
    check("superstore.quality.freshness_separate_from_headline", pillars.get("historical") is True, "historical=True")
    rows = api.get(f"/datasets/{dataset_id}/rows", params={"limit": 5})
    check("superstore.rows_readable", rows.status_code == 200, rows.status_code)
    profile = api.get(f"/datasets/{dataset_id}/profile")
    check("superstore.profile_readable", profile.status_code == 200, profile.status_code)


def datasets_delivery() -> None:
    api = Api(SEED["delivery"]["email"])
    frame = pd.read_csv(FIXTURES / "delivery_jl.csv")
    values = kpi_map(api.get("/dashboard").json())
    km = frame["Km"].astype(str).str.replace(",", ".").astype(float).sum()
    check("delivery.kpi.deliveries_total", int(values["deliveries_total"]) == len(frame), f"api={values['deliveries_total']} csv={len(frame)}")
    check("delivery.kpi.completed", int(values["deliveries_completed"]) == int((frame["Statut"] == "Livrée").sum()), f"api={values['deliveries_completed']}")
    check("delivery.kpi.failed", int(values["deliveries_failed"]) == int((frame["Statut"] == "Échec").sum()), f"api={values['deliveries_failed']}")
    check("delivery.kpi.distance_km", abs(float(values["distance_total_km"]) - km) < 0.05, f"api={values['distance_total_km']} csv={km}")
    check("delivery.kpi.transport_revenue", abs(float(values["transport_revenue"]) - float(frame["Montant"].sum())) < 0.01, f"api={values['transport_revenue']} csv={frame['Montant'].sum()}")
    check("delivery.kpi.active_drivers", int(values["active_drivers"]) == frame["Chauffeur"].nunique(), f"api={values['active_drivers']} csv={frame['Chauffeur'].nunique()}")
    retail = api.get("/retail/status").json()
    check("delivery.retail_declared_incompatible_not_faked", retail["module_compatibility"]["compatible"] is False, retail["module_compatibility"])
    check("delivery.no_fake_retail_revenue", values.get("revenue") in (None, 0), f"revenue={values.get('revenue')}")


def source_switch() -> None:
    """Uploading a second file and switching the active source must change KPIs and back."""
    api = Api(SEED["superstore"]["email"])
    before = kpi_map(api.get("/dashboard").json())
    sources = api.get("/datasets/sources").json()
    deliveries = [s for s in sources if s["display_name"] == "delivery_jl.csv"]
    if not deliveries:
        upload = api.request("POST", "/datasets/upload", data={"module_code": "retail"}, files={"file": ("delivery_jl.csv", (FIXTURES / "delivery_jl.csv").read_bytes(), "text/csv")})
        check("switch.upload_second_file", upload.status_code == 201, upload.status_code)
        sources = api.get("/datasets/sources").json()
        deliveries = [s for s in sources if s["display_name"] == "delivery_jl.csv"]
    superstore = next(s for s in sources if s["display_name"] == "Superstore-utf8.csv")
    delivery = deliveries[0]
    switched = api.request("PUT", "/datasets/sources/active", json={"source_type": "dataset", "source_id": delivery["source_id"]})
    check("switch.activate_delivery_ok", switched.status_code == 200, switched.status_code)
    after = kpi_map(api.get("/dashboard").json())
    check("switch.kpis_change_with_file", after.get("deliveries_total") == 30 and after.get("revenue") != before.get("revenue"), {"before_revenue": before.get("revenue"), "after_deliveries": after.get("deliveries_total")})
    back = api.request("PUT", "/datasets/sources/active", json={"source_type": "dataset", "source_id": superstore["source_id"]})
    restored = kpi_map(api.get("/dashboard").json())
    check("switch.restore_superstore", back.status_code == 200 and restored.get("revenue") == before.get("revenue"), restored.get("revenue"))


def modules() -> None:
    api = Api(SEED["superstore"]["email"])
    stamp = uuid4().hex[:6]
    me = api.get("/auth/me").json()
    check("module.auth_me", me["user"]["role"] == "owner" and me["company"]["name"] == "Superstore Local", me["company"]["name"])

    for path in ("/retail/products", "/retail/orders", "/retail/customers", "/retail/inventory"):
        response = api.get(path)
        check(f"retail.{path.rsplit('/', 1)[1]}", response.status_code == 200, response.status_code)

    created = api.request("POST", "/crm/clients", json={"first_name": "Journey", "last_name": f"Client{stamp}", "email": f"journey{stamp}@local-validation.ca", "phone": "+1514555" + str(int(stamp, 16) % 10000).zfill(4)})
    check("crm.create_client", created.status_code in (200, 201), created.status_code)
    client_id = created.json().get("id") if created.status_code in (200, 201) else None
    if client_id:
        listing = api.get("/crm/clients").json()
        items = listing if isinstance(listing, list) else listing.get("items", listing.get("clients", []))
        check("crm.client_listed", any(i.get("id") == client_id for i in items), len(items))
        check("crm.client_360", api.get(f"/crm/clients/{client_id}/360").status_code == 200)
        weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday"]
        hours = api.request("PUT", "/crm/settings/business-hours", json={"timezone": "America/Toronto", "hours": {day: [{"open": "09:00", "close": "17:00"}] for day in weekdays}})
        check("crm.business_hours_saved", hours.status_code == 200, hours.status_code)
        slot_day = date.today() + timedelta(days=1)
        while slot_day.weekday() > 4:
            slot_day += timedelta(days=1)
        start = datetime(slot_day.year, slot_day.month, slot_day.day, 10, 0, tzinfo=ZoneInfo("America/Toronto")).isoformat()
        appointment = api.request("POST", "/crm/appointments", json={"client_id": client_id, "title": "Journey appointment", "start_time": start, "duration_minutes": 30})
        check("crm.calendar_create_appointment", appointment.status_code in (200, 201), appointment.text[:160] if appointment.status_code >= 300 else appointment.status_code)
        check("crm.calendar_list_appointments", api.get("/crm/appointments").status_code == 200)
        if appointment.status_code in (200, 201):
            check("crm.calendar_cancel_appointment", api.request("POST", f"/crm/appointments/{appointment.json()['id']}/cancel").status_code == 200)
        check("crm.kpis", api.get("/crm/kpis").status_code == 200)
        search = api.get("/crm/search", params={"q": f"Client{stamp}"}).json()["results"]["clients"]
        check("crm.search_finds_client", len(search) == 1, f"q=Client{stamp} found={len(search)} created_last_name={created.json().get('last_name')}")
        SEED.setdefault("_journey", {})["crm_client_id"] = client_id
        SEED["_journey"]["crm_client_name"] = f"Client{stamp}"

    transaction = api.request("POST", "/accounting/transactions", json={"transaction_type": "income", "category": "sales", "description": f"Journey sale {stamp}", "amount": 115.0, "subtotal_amount": 100.0, "tax_amount": 15.0, "currency": "USD", "status": "completed", "is_confirmed": True})
    check("accounting.create_transaction", transaction.status_code in (200, 201), transaction.text[:200] if transaction.status_code >= 300 else transaction.status_code)
    invoice = api.request("POST", "/accounting/invoices", json={"invoice_number": f"J-{stamp}", "invoice_type": "receivable", "party_name": "Journey Customer", "due_date": (date.today() + timedelta(days=30)).isoformat(), "total_amount": 230.0, "tax_amount": 30.0, "subtotal_amount": 200.0, "currency": "USD", "status": "open"})
    check("accounting.create_invoice", invoice.status_code in (200, 201), invoice.text[:200] if invoice.status_code >= 300 else invoice.status_code)
    for path in ("/accounting/overview", "/accounting/overview/unified", "/accounting/transactions", "/accounting/invoices", "/accounting/statements", "/accounting/intelligence", "/accounting/anomalies", "/accounting/forecast/cashflow", "/accounting/margins", "/tax/overview"):
        response = api.get(path)
        check(f"accounting.get{path}", response.status_code == 200, response.status_code if response.status_code == 200 else response.text[:160])

    employee = api.request("POST", "/employees", json={"first_name": "Journey", "last_name": f"Emp{stamp}", "email": f"emp{stamp}@local-validation.ca", "password": "Local-Validation-2026!Pw", "role": "user", "job_title": "Analyst", "department": "Opérations"})
    check("hr.create_employee", employee.status_code in (200, 201), employee.text[:200] if employee.status_code >= 300 else employee.status_code)
    leave = api.request("POST", "/hr/leaves", json={"leave_type": "vacation", "start_date": (date.today() + timedelta(days=10)).isoformat(), "end_date": (date.today() + timedelta(days=12)).isoformat(), "days_count": 3})
    check("hr.create_leave", leave.status_code in (200, 201), leave.text[:200] if leave.status_code >= 300 else leave.status_code)
    overview = api.get("/hr/overview").json()
    check("hr.overview_counts_new_employee", overview["total_employees"] >= 2, overview["total_employees"])
    for path in ("/hr/employees", "/hr/leaves", "/hr/skills", "/hr/reviews", "/hr/job-descriptions"):
        check(f"hr.get{path}", api.get(path).status_code == 200)

    for path in ("/ads/status", "/ads/performance/summary"):
        response = api.get(path)
        note(f"marketing.get{path}", f"status={response.status_code} (no Google/Meta Ads provider is configured on the local stack)")
    for path in ("/automations", "/ocr/documents", "/legal/documents"):
        response = api.get(path)
        check(f"entitlements.professional_5_module_cap_blocks_inactive{path}", response.status_code == 403 and "module_inactive" in response.text, response.status_code)
    for path in ("/voice/capabilities", "/voice/config"):
        response = api.get(path)
        note(f"voice.get{path}", f"status={response.status_code} (voice module not activated in the local seed)")
    for path in ("/live/dashboard", "/live/metrics", "/live/sources", "/live/sectors", "/agents"):
        response = api.get(path)
        check(f"module.get{path}", response.status_code == 200, response.status_code if response.status_code == 200 else response.text[:160])

    conversation = api.request("POST", "/ai/chat/conversations", json={"title": "Journey IA Central"})
    check("ia_central.create_conversation", conversation.status_code in (200, 201), conversation.status_code)
    if conversation.status_code in (200, 201):
        reply = api.request("POST", f"/ai/central/conversations/{conversation.json()['id']}/messages", json={"content": "Combien de commandes dans la source active ?"})
        body = reply.text[:300].replace("\n", " ")
        note("ia_central.message_roundtrip_local_no_llm_provider", f"status={reply.status_code} body={body}")

    base = Api(SEED["probe"]["email"])
    for path in ("/hr/overview", "/retail/orders"):
        response = base.get(path)
        check(f"entitlements.base_plan_without_module_blocks{path}", response.status_code in (402, 403, 409), response.status_code)
    check("entitlements.base_plan_active_module_crm_ok", base.get("/crm/kpis").status_code == 200)


def isolation() -> None:
    a = Api(SEED["superstore"]["email"])
    probe = Api(SEED["probe"]["email"])
    delivery = Api(SEED["delivery"]["email"])
    dataset_a = SEED["superstore"]["dataset_id"]
    dataset_probe = SEED["probe"]["dataset_id"]

    for path in (f"/datasets/{dataset_a}", f"/datasets/{dataset_a}/quality", f"/datasets/{dataset_a}/rows", f"/datasets/{dataset_a}/profile", f"/datasets/{dataset_a}/cleaning", f"/datasets/{dataset_a}/export"):
        response = probe.get(path)
        check(f"isolation.probe_cannot_read_superstore{path.replace(dataset_a, '{id}')}", response.status_code == 404, response.status_code)
    check("isolation.probe_cannot_delete_superstore_dataset", probe.request("DELETE", f"/datasets/{dataset_a}").status_code == 404)
    recompute = probe.request("POST", f"/datasets/{dataset_a}/quality/recompute")
    check("isolation.probe_cannot_recompute_superstore_quality", recompute.status_code == 404, recompute.status_code)
    listing = probe.get("/datasets").json()
    check("isolation.probe_list_only_own", {d["id"] for d in listing} == {dataset_probe}, len(listing))
    check("isolation.superstore_list_has_no_probe_file", dataset_probe not in {d["id"] for d in a.get("/datasets").json()})
    for spoof in (
        {"params": {"company_id": SEED["superstore"]["company_id"]}},
        {"headers": {**probe.headers, "X-Company-Id": SEED["superstore"]["company_id"]}},
    ):
        response = probe.http.request("GET", "/datasets", **({"headers": probe.headers} | {k: v for k, v in spoof.items() if k == "headers"}), params=spoof.get("params"))
        ids = {d["id"] for d in response.json()} if response.status_code == 200 else set()
        check("isolation.company_id_spoof_ignored", dataset_a not in ids, f"{response.status_code} ids={len(ids)}")
    dashboard = probe.get("/dashboard").text
    check("isolation.probe_dashboard_has_no_superstore_data", "Superstore" not in dashboard and "27247" not in dashboard)
    check("isolation.superstore_dashboard_has_no_probe_marker", PROBE_MARKER not in a.get("/dashboard").text and PROBE_MARKER not in a.get("/datasets").text)
    check("isolation.delivery_dashboard_has_no_superstore_data", "Superstore" not in delivery.get("/dashboard").text)

    journey = SEED.get("_journey", {})
    if journey.get("crm_client_id"):
        client_id = journey["crm_client_id"]
        check("isolation.crm_client_idor_404", probe.get(f"/crm/clients/{client_id}").status_code == 404)
        check("isolation.crm_client_360_idor_404", probe.get(f"/crm/clients/{client_id}/360").status_code == 404)
        check("isolation.crm_list_hides_foreign_client", journey["crm_client_name"] not in probe.get("/crm/clients").text)
        found = probe.get("/crm/search", params={"q": journey["crm_client_name"]}).json()["results"]
        check("isolation.crm_search_hides_foreign_client", not any(found.values()), {k: len(v) for k, v in found.items()})
    for path in ("/accounting/transactions", "/accounting/invoices"):
        check(f"isolation.probe_{path.rsplit('/', 1)[1]}_empty_of_superstore_entries", "Journey" not in probe.get(path).text)

    operator = Api(SEED["platform"]["email"])
    identity = operator.get("/auth/me").json()
    check("pmc.identity_has_no_tenant_organizations", identity.get("organizations") == [] and identity["user"]["permissions"] == [], identity["company"]["name"])
    business_routes = [
        "/datasets", f"/datasets/{dataset_a}", f"/datasets/{dataset_a}/rows", f"/datasets/{dataset_a}/quality", "/dashboard", "/live/dashboard",
        "/accounting/overview", "/accounting/transactions", "/accounting/invoices", "/tax/overview", "/hr/employees", "/hr/overview", "/employees",
        "/crm/clients", "/crm/appointments", "/crm/summary", "/retail/orders", "/retail/customers", "/ocr/documents", "/legal/documents",
        "/ai/chat/conversations", "/voice/business-profile", "/voice/auth/audit", "/retail/products", "/datasets/sources", "/crm/search?q=Journey",
    ]
    for path in business_routes:
        response = operator.get(path)
        check(f"pmc.business_route_forbidden{path.split('?')[0].replace(dataset_a, '{id}')}", response.status_code == 403, response.status_code)
    spoofed = operator.get("/datasets", params={"company_id": SEED["superstore"]["company_id"]})
    check("pmc.company_id_param_does_not_unlock_business_data", spoofed.status_code == 403, spoofed.status_code)
    upload = operator.request("POST", "/datasets/upload", data={"module_code": "retail"}, files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")})
    check("pmc.cannot_upload_into_tenant_space", upload.status_code == 403, upload.status_code)

    private_markers = ["Superstore-utf8", "delivery_jl", PROBE_MARKER, "Claire Gute", "Darrin Van Huff", "Journey", "owner.superstore@", "Jean Tremblay", "27247"]
    for path in ("/platform/overview", "/platform/command", "/platform/catalog", "/platform/notifications", "/platform/metrics/stats", "/platform/metrics/mrr-history", "/platform/metrics/availability", "/platform/metrics/incidents"):
        response = operator.get(path)
        leaked = [m for m in private_markers if m in response.text]
        check(f"pmc.platform_endpoint_no_tenant_business_data{path}", response.status_code == 200 and not leaked, f"{response.status_code} leaked={leaked}")
    export = operator.get("/platform/reports/export")
    check("pmc.report_export_no_tenant_business_data", not [m for m in private_markers if m in export.text], export.status_code)
    overview = operator.get("/platform/overview").json()
    names = {c["name"] for c in overview["companies"]}
    check("pmc.overview_lists_companies_as_saas_metadata_only", {"Superstore Local", "Delivery JL Local", "Isolation Probe Local"} <= names, sorted(names))
    allowed = {"id", "name", "country", "city", "latitude", "longitude", "timezone", "sector", "sector_code", "website", "public_description", "logo_url", "plan", "globe_visible", "account_status", "classification", "billing_status", "current_period_end", "trial_started_at", "cancel_at_period_end", "created_at", "last_activity_at", "ai_credits_used", "enabled_modules", "ai_credits_balance_period", "ai_credits_last_recorded", "purchased_credits_balance", "payment_profile", "diagnostics"}
    extra = {key for company in overview["companies"] for key in company} - allowed
    check("pmc.company_rows_only_allow_listed_fields", not extra, sorted(extra))

    tenant_on_platform = a.get("/platform/overview")
    check("pmc.tenant_owner_cannot_read_platform_overview", tenant_on_platform.status_code in (401, 403), tenant_on_platform.status_code)
    check("pmc.tenant_owner_cannot_read_platform_stats", a.get("/platform/metrics/stats").status_code in (401, 403))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", default=None)
    args = parser.parse_args()
    if not API.startswith(("http://127.0.0.1", "http://localhost")) or not PASSWORD:
        print("REFUSED: SEED_API_BASE must be local and SEED_PASSWORD set", file=sys.stderr)
        return 2
    for step in (datasets_superstore, datasets_delivery, source_switch, modules, isolation):
        try:
            step()
        except Exception as exc:  # noqa: BLE001 - surface the failing step honestly
            check(f"{step.__name__}.completed", False, f"{type(exc).__name__}: {str(exc)[:200]}")
    failures = [r for r in results if r["status"] == "FAIL"]
    print(f"\nSUMMARY pass={sum(r['status'] == 'PASS' for r in results)} fail={len(failures)} notes={sum(r['status'] == 'NOTE' for r in results)}")
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
