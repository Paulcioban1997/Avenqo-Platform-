"""Recalcule la qualité des datasets existants d'une entreprise (Sandbox).

Corrige les scores hérités (ex. Superstore à 20/100) en appliquant le moteur de
qualité actuel : qualité intrinsèque, complétude, couverture analytique et
fraîcheur sont calculées séparément. Aucun score n'est forcé.

Garanties :
- une entreprise à la fois (``--company-id``), session liée à ce tenant (RLS) ;
- lecture seule des fichiers originaux : jamais modifiés ni supprimés ;
- seules écritures : ligne ``data_quality_reports`` et clés ``quality_*`` de
  ``metadata.json`` ; idempotent (un second passage renvoie ``unchanged``) ;
- simulation par défaut ; ``--apply`` exige ``--confirm-environment`` égal à
  la variable ``ENVIRONMENT`` (et refuse ``production``) ;
- aucune valeur secrète n'est affichée ; seuls ids, noms de fichiers et scores.

Usage :
    python scripts/recompute_dataset_quality.py --company-id <uuid>
    python scripts/recompute_dataset_quality.py --company-id <uuid> --name-contains superstore
    python scripts/recompute_dataset_quality.py --company-id <uuid> --apply --confirm-environment sandbox

Variables : DATABASE_URL (ou DATABASE_PUBLIC_URL), ENVIRONMENT, et la même
configuration de stockage que l'API (ARTIFACT_ROOT / DATASET_S3_*).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from uuid import UUID

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

PRODUCTION_NAMES = {"production", "prod"}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--company-id",
        action="append",
        required=True,
        type=UUID,
        help="Entreprise ciblée (répétable). Le tenant est lié à la session.",
    )
    parser.add_argument("--dataset-id", action="append", type=UUID, default=None)
    parser.add_argument("--name-contains", default=None, help="Filtre insensible à la casse sur le nom")
    parser.add_argument("--apply", action="store_true", help="Écrit réellement (sinon simulation)")
    parser.add_argument("--confirm-environment", default=None)
    return parser


def run(argv: list[str] | None = None, *, session_factory=None, ingestion_factory=None) -> int:
    args = _build_parser().parse_args(argv)
    environment = os.environ.get("ENVIRONMENT", "").strip().lower()

    if args.apply:
        if not environment or args.confirm_environment != os.environ.get("ENVIRONMENT", "").strip():
            print("Explicit environment confirmation required; no changes applied.", file=sys.stderr)
            return 2
        if environment in PRODUCTION_NAMES:
            print("Refusing to apply in a production environment; Sandbox only.", file=sys.stderr)
            return 2

    if session_factory is None:
        from scripts.database_runtime import require_database_url

        os.environ.setdefault("DATABASE_URL", require_database_url())
        from backend.app.database.session import SessionLocal

        session_factory = SessionLocal

    from backend.app.services.dataset_quality_recompute_service import (
        DatasetQualityRecomputeService,
    )
    from backend.app.services.tenant_rls import apply_tenant_rls
    from shared.ai_engine.contracts import TenantContext

    report: dict[str, object] = {
        "environment": environment or None,
        "applied": bool(args.apply),
        "companies": [],
    }
    exit_code = 0
    for company_id in args.company_id:
        session = session_factory()
        try:
            apply_tenant_rls(session, company_id)
            ingestion = (
                ingestion_factory(session) if ingestion_factory is not None else _ingestion(session)
            )
            service = DatasetQualityRecomputeService(ingestion)
            results = service.recompute_company(
                TenantContext(company_id),
                apply=bool(args.apply),
                dataset_ids=set(args.dataset_id) if args.dataset_id else None,
                name_contains=args.name_contains,
            )
        except Exception as exc:  # pragma: no cover - operational guard
            session.rollback()
            print(f"Recompute failed for {company_id}: {type(exc).__name__}", file=sys.stderr)
            exit_code = 1
            continue
        finally:
            session.close()
        counts: dict[str, int] = {}
        for item in results:
            counts[item.status] = counts.get(item.status, 0) + 1
        report["companies"].append(  # type: ignore[union-attr]
            {
                "company_id": str(company_id),
                "datasets": len(results),
                "status_counts": counts,
                "results": [item.to_dict() for item in results],
            }
        )
        if counts.get("error"):
            exit_code = 1
    print(json.dumps(report, indent=2, default=str))
    return exit_code


def _ingestion(session):
    from backend.app.dependencies.datasets import (
        get_company_dataset_ingestion_service,
        get_data_import_policy,
    )

    return get_company_dataset_ingestion_service(
        db=session,
        quota=get_data_import_policy(db=session),
        dispatcher=None,
    )


def main() -> int:
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
