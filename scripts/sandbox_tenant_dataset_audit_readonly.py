"""Read-only audit of the datasets of named tenants on the AVENQO Sandbox database.

Built for companies whose data exists only in the Sandbox database (Produits Ero,
Arcocim): it prints dataset METADATA only (file name, row/column counts,
status, newest quality report score). It never prints row
content, column values, customer names or amounts, never writes, and refuses
production. Every query runs in a READ ONLY transaction bound to the tenant (RLS).

    AVENQO_AUDIT_TARGET=sandbox AVENQO_AUDIT_DATABASE_URL=postgresql://... \
        python scripts/sandbox_tenant_dataset_audit_readonly.py --name Ero --name Arcocim [--redact-file-names]

AVENQO_AUDIT_TARGET=local is accepted only when the database host is localhost.
Exit codes: 0 ok, 2 refused (missing/unsafe configuration), 3 no company matched.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, func, select, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

PRODUCTION_MARKERS = ("avenqo.ca", "production", "prod.")


def _refuse(message: str) -> None:
    print(f"REFUSED: {message}", file=sys.stderr)
    raise SystemExit(2)


def _resolve_companies(url: str, needles: list[str]) -> list[tuple[str, str]]:
    from backend.app.models import Company
    from backend.app.services.tenant_rls import apply_platform_rls

    engine = create_engine(url)
    with Session(engine) as db:
        postgres = make_url(url).get_backend_name() == "postgresql"
        if postgres:
            db.execute(text("SET TRANSACTION READ ONLY"))
        found: list[tuple[str, str]] = []
        for platform_context in (False, True):
            if platform_context:
                if not postgres:
                    break
                db.rollback()
                db.execute(text("SET TRANSACTION READ ONLY"))
                apply_platform_rls(db)
                db.execute(text("SET LOCAL ROLE avenqo_platform"))
            rows = db.execute(select(Company.id, Company.name)).all()
            found = [
                (str(row.id), row.name)
                for row in rows
                if not needles or any(needle in row.name.lower() for needle in needles)
            ]
            if found:
                break
        db.rollback()
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", action="append", default=[], required=True, help="Case-insensitive company name filter (repeatable).")
    parser.add_argument("--redact-file-names", action="store_true", help="Replace dataset file names with ordinal labels.")
    args = parser.parse_args()

    target = os.getenv("AVENQO_AUDIT_TARGET", "")
    url = os.getenv("AVENQO_AUDIT_DATABASE_URL", "")
    if target not in {"sandbox", "local"}:
        _refuse("set AVENQO_AUDIT_TARGET=sandbox to confirm this is the Sandbox database.")
    if not url:
        _refuse("AVENQO_AUDIT_DATABASE_URL is not set.")
    host = (make_url(url).host or "").lower()
    if any(marker in host for marker in PRODUCTION_MARKERS) or os.getenv("ENVIRONMENT", "").strip().lower() in {"production", "prod"}:
        _refuse("production-looking target; Sandbox only.")
    if target == "local" and host not in {"localhost", "127.0.0.1", "::1"}:
        _refuse("AVENQO_AUDIT_TARGET=local requires a localhost database.")

    from backend.app.models import Dataset
    from backend.app.models.data_quality_report import DataQualityReport
    from backend.app.services.tenant_rls import apply_tenant_rls

    needles = [name.lower() for name in args.name]
    companies = _resolve_companies(url, needles)
    if not companies:
        print(json.dumps({"matched_companies": 0, "names": args.name}, indent=2))
        return 3

    engine = create_engine(url)
    report: dict[str, object] = {"target": target, "read_only": True, "companies": []}
    for company_id, company_name in companies:
        with Session(engine) as db:
            postgres = make_url(url).get_backend_name() == "postgresql"
            if postgres:
                db.execute(text("SET TRANSACTION READ ONLY"))
            from uuid import UUID

            apply_tenant_rls(db, UUID(company_id))
            datasets = db.execute(
                select(
                    Dataset.id, Dataset.name, Dataset.type, Dataset.rows_count,
                    Dataset.columns_count, Dataset.status, Dataset.uploaded_at,
                ).order_by(Dataset.uploaded_at)
            ).all()
            entries = []
            for index, row in enumerate(datasets, start=1):
                newest = db.execute(
                    select(
                        DataQualityReport.quality_score, DataQualityReport.duplicates,
                        DataQualityReport.missing_values, DataQualityReport.created_at,
                    )
                    .where(DataQualityReport.dataset_id == row.id)
                    .order_by(DataQualityReport.created_at.desc())
                    .limit(1)
                ).first()
                entries.append({
                    "dataset_id": str(row.id),
                    "file_name": f"dataset-{index}" if args.redact_file_names else row.name,
                    "type": row.type,
                    "rows": row.rows_count,
                    "columns": row.columns_count,
                    "newest_quality_report_score": newest.quality_score if newest else None,
                    "newest_quality_report_duplicates": newest.duplicates if newest else None,
                    "newest_quality_report_missing_values": newest.missing_values if newest else None,
                    "newest_quality_report_at": newest.created_at.isoformat() if newest else None,
                    "status": str(row.status),
                    "uploaded_at": row.uploaded_at.isoformat() if row.uploaded_at else None,
                })
            total = db.scalar(select(func.count()).select_from(Dataset))
            db.rollback()
        report["companies"].append({"company_id": company_id, "company_name": company_name, "datasets_count": total, "datasets": entries})
    report["next_step"] = (
        "Dry-run the recompute per company: python scripts/recompute_dataset_quality.py --company-id <id> "
        "(no --apply unless the owner approves on the Sandbox)."
    )
    print(json.dumps(report, indent=2, default=str, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
