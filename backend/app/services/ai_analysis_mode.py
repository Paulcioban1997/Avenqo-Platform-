"""Per-company AI analysis modes.

New companies start in ``classic``: data can be viewed and IA Central stays
available when a person asks, but connector dataset evaluation does not run
automatically. ``on_demand`` keeps automatic evaluation off and lets an owner
or admin start due evaluations. ``proactive`` is the only mode that the
connector AI scheduler processes.

Existing companies without explicit consent start in ``classic``; migration 0118
only preserves ``proactive`` for companies with an explicit
``company_scheduler_opt_ins`` row for ``connector_ai_evaluation``. Unknown or
missing values fail closed to ``classic``.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from backend.app.models.audit_log import AuditLogEntry
from backend.app.models.company import Company

AI_ANALYSIS_MODES = ("classic", "on_demand", "proactive")
DEFAULT_NEW_COMPANY_AI_ANALYSIS_MODE = "classic"
AUTOMATIC_AI_ANALYSIS_MODE = "proactive"
MANUAL_AI_ANALYSIS_MODES = frozenset({"on_demand", "proactive"})


class AIAnalysisModeError(ValueError):
    pass


def normalize_ai_analysis_mode(value: str | None) -> str:
    if value in AI_ANALYSIS_MODES:
        return value
    return DEFAULT_NEW_COMPANY_AI_ANALYSIS_MODE


def company_allows_automatic_ai_analysis(mode: str | None) -> bool:
    return normalize_ai_analysis_mode(mode) == AUTOMATIC_AI_ANALYSIS_MODE


def company_allows_manual_ai_analysis(mode: str | None) -> bool:
    return normalize_ai_analysis_mode(mode) in MANUAL_AI_ANALYSIS_MODES


def ai_analysis_profile(company: Company | None) -> dict[str, Any]:
    mode = normalize_ai_analysis_mode(getattr(company, "ai_analysis_mode", None) if company is not None else None)
    return {
        "mode": mode,
        "automatic_analysis": company_allows_automatic_ai_analysis(mode),
        "manual_analysis": company_allows_manual_ai_analysis(mode),
        "modes": list(AI_ANALYSIS_MODES),
    }


def set_ai_analysis_mode(
    session: Session,
    company_id: UUID,
    mode: str,
    *,
    actor_user_id: UUID | None,
) -> dict[str, Any]:
    if mode not in AI_ANALYSIS_MODES:
        raise AIAnalysisModeError("invalid_ai_analysis_mode")
    company = session.get(Company, company_id)
    if company is None:
        raise AIAnalysisModeError("company_not_found")
    previous = normalize_ai_analysis_mode(company.ai_analysis_mode)
    company.ai_analysis_mode = mode
    if previous != mode:
        session.add(
            AuditLogEntry(
                actor_user_id=actor_user_id,
                action="company.ai_analysis_mode_updated",
                target_type="company",
                target_id=str(company_id),
                company_id=company_id,
                safe_metadata={"previous": previous, "mode": mode},
            )
        )
    session.flush()
    return ai_analysis_profile(company)
