"""Seed a LOCAL validation stack (never Sandbox, never Production).

Creates three throw-away tenants plus a PMC platform operator on a local
PostgreSQL, then ingests the repository fixtures through the real upload API
(real ingestion, cleaning and quality scoring):

- ``Superstore Local`` (retail, Professional): ``tests/fixtures/data_quality/Superstore-utf8.csv``
- ``Delivery JL Local`` (transport, Professional): ``tests/fixtures/data_quality/delivery_jl.csv``
- ``Isolation Probe Local`` (consulting, Base): a tiny file with a unique marker
- ``PMC Solutions AI Inc.`` operator (platform role, no tenant data)

Usage (all variables required, host must be localhost):
    SEED_OWNER_DATABASE_URL=postgresql+psycopg2://postgres:${PG_PASSWORD}@localhost:5432/avenqo_local \
    SEED_API_BASE=http://127.0.0.1:8100/api/v1 SEED_PASSWORD=... \
    python scripts/final_validation_seed_local.py

Writes ``seed-output.json`` (ids and emails only, never passwords) to ``SEED_OUT``.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.core.security import hash_password  # noqa: E402
from backend.app.models import BillingAccount, Company, CompanyStatus, User, UserRole  # noqa: E402
from backend.app.models.company_membership import CompanyMembership  # noqa: E402
from backend.app.services.module_entitlement_service import ModuleEntitlementService  # noqa: E402
from shared.ai_engine.contracts import TenantContext  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "data_quality"

TENANTS = [
    {
        "key": "superstore", "name": "Superstore Local", "slug": "superstore-local", "industry": "Retail",
        "plan": "professional", "modules": ["retail", "crm", "accounting", "hr", "marketing"],
        "email": "owner.superstore@local-validation.ca", "file": FIXTURES / "Superstore-utf8.csv", "module_code": "retail",
        "city": "Montreal", "country": "Canada", "lat": 45.5017, "lon": -73.5673, "currency": "USD",
    },
    {
        "key": "delivery", "name": "Delivery JL Local", "slug": "delivery-jl-local", "industry": "Transport",
        "plan": "professional", "modules": ["retail", "crm", "accounting", "hr", "marketing"],
        "email": "owner.delivery@local-validation.ca", "file": FIXTURES / "delivery_jl.csv", "module_code": "retail",
        "city": "Toronto", "country": "Canada", "lat": 43.6532, "lon": -79.3832, "currency": "CAD",
    },
    {
        "key": "probe", "name": "Isolation Probe Local", "slug": "isolation-probe-local", "industry": "Consulting",
        "plan": "base", "modules": ["crm", "accounting"],
        "email": "owner.probe@local-validation.ca", "file": None, "module_code": "retail",
        "city": "Quebec", "country": "Canada", "lat": 46.8139, "lon": -71.208, "currency": "CAD",
    },
]
PLATFORM_EMAIL = "operator.pmc@local-validation.ca"
PROBE_MARKER = "ISOLATION-PROBE-MARKER-7f3a91"


def main() -> int:
    owner_url = os.environ.get("SEED_OWNER_DATABASE_URL")
    api_base = os.environ.get("SEED_API_BASE")
    password = os.environ.get("SEED_PASSWORD")
    out = Path(os.environ.get("SEED_OUT", "/tmp/stack/seed-output.json"))
    if not (owner_url and api_base and password):
        print("REFUSED: SEED_OWNER_DATABASE_URL, SEED_API_BASE and SEED_PASSWORD are required", file=sys.stderr)
        return 2
    if make_url(owner_url).host not in {"localhost", "127.0.0.1"} or not api_base.startswith(("http://127.0.0.1", "http://localhost")):
        print("REFUSED: local targets only", file=sys.stderr)
        return 2

    engine = create_engine(owner_url)
    output: dict[str, dict] = {}
    with Session(engine) as session:
        for spec in TENANTS:
            company = session.scalar(select(Company).where(Company.slug == spec["slug"]))
            if company is None:
                company = Company(
                    name=spec["name"], slug=spec["slug"], email=spec["email"], billing_email=spec["email"],
                    country=spec["country"], city=spec["city"], latitude=spec["lat"], longitude=spec["lon"],
                    timezone="America/Toronto", industry=spec["industry"], subscription_plan=spec["plan"],
                    status=CompanyStatus.ACTIVE, currency_code=spec["currency"], preferred_language="fr",
                    platform_globe_visible=True,
                )
                session.add(company)
                session.flush()
                user = User(
                    company_id=company.id, first_name="Owner", last_name=spec["key"].title(), email=spec["email"],
                    password_hash=hash_password(password), role=UserRole.OWNER, is_active=True,
                    email_verified_at=datetime.now(timezone.utc),
                )
                session.add(user)
                session.flush()
                session.add(CompanyMembership(user_id=user.id, company_id=company.id, role=UserRole.OWNER, is_active=True))
                session.add(BillingAccount(company_id=company.id, plan_code=spec["plan"], status="active"))
                session.flush()
                service = ModuleEntitlementService(session)
                for module in spec["modules"]:
                    service.activate_module(TenantContext(company_id=company.id), module)
                session.commit()
            owner = session.scalar(select(User).where(User.email == spec["email"]))
            if owner is not None and session.scalar(
                select(CompanyMembership.id).where(CompanyMembership.user_id == owner.id, CompanyMembership.company_id == company.id)
            ) is None:
                session.add(CompanyMembership(user_id=owner.id, company_id=company.id, role=UserRole.OWNER, is_active=True))
                session.commit()
            output[spec["key"]] = {"company_id": str(company.id), "email": spec["email"], "plan": spec["plan"]}

        platform_company = session.scalar(select(Company).where(Company.slug == "pmc-solutions-ai-local"))
        if platform_company is None:
            platform_company = Company(
                name="PMC Solutions AI Inc.", slug="pmc-solutions-ai-local", email="pmc.internal@local-validation.ca",
                billing_email="pmc.internal@local-validation.ca", country="Canada", timezone="America/Toronto",
                industry="Avenqo Platform Operations", subscription_plan="enterprise", status=CompanyStatus.ACTIVE,
            )
            session.add(platform_company)
            session.flush()
            session.add(BillingAccount(company_id=platform_company.id, plan_code="enterprise", status="active"))
            session.add(User(
                company_id=platform_company.id, first_name="PMC", last_name="Operator", email=PLATFORM_EMAIL,
                password_hash=hash_password(password), role=UserRole.OWNER, is_active=True, is_platform_admin=True,
                platform_role="PLATFORM_SUPER_ADMIN", email_verified_at=datetime.now(timezone.utc),
            ))
            session.commit()
        output["platform"] = {"company_id": str(platform_company.id), "email": PLATFORM_EMAIL}

    with httpx.Client(base_url=api_base, timeout=180) as client:
        for spec in TENANTS:
            login = client.post("/auth/login", json={"email": spec["email"], "password": password})
            if login.status_code != 200:
                print(f"login failed for {spec['key']}: {login.status_code} {login.text[:200]}", file=sys.stderr)
                return 1
            token = login.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}
            if spec["key"] == "probe":
                payload = f"id,note,amount\n1,{PROBE_MARKER},10\n2,{PROBE_MARKER}-b,20\n".encode()
                files = {"file": ("probe.csv", payload, "text/csv")}
            else:
                files = {"file": (spec["file"].name, spec["file"].read_bytes(), "text/csv")}
            filename = "probe.csv" if spec["key"] == "probe" else spec["file"].name
            existing = client.get("/datasets", headers=headers)
            match = next((d for d in existing.json() if isinstance(d, dict) and filename == (d.get("original_filename") or d.get("name"))), None) if existing.status_code == 200 else None
            if match is not None:
                output[spec["key"]]["dataset_id"] = match["id"]
                continue
            upload = client.post("/datasets/upload", headers=headers, data={"module_code": spec["module_code"]}, files=files)
            print(spec["key"], "upload", upload.status_code, str(upload.json())[:300] if upload.headers.get("content-type", "").startswith("application/json") else upload.text[:200])
            if upload.status_code >= 300:
                return 1
            output[spec["key"]]["dataset_id"] = upload.json().get("dataset_id")
    out.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
