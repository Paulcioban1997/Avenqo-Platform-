"""AVENQO Academy & Contextual AI Guide API (no 12th ERP module; included in all 3 plans)."""

from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, require_platform_admin
from backend.app.models.academy import UserAcademyProgress
from shared.academy_catalog import (
    ACADEMY_GUIDES,
    ACADEMY_VERSION,
    LAST_UPDATED,
    PRACTICE_EXERCISES,
    ROLE_TOURS,
    resolve_contextual_guide,
)

router = APIRouter(prefix="/academy", tags=["academy"])


class AcademyProgressUpdate(BaseModel):
    guide_slug: str = Field(..., min_length=1, max_length=120)
    tour_step: int = Field(default=0, ge=0, le=100)
    completed: bool = False


class ContextualHelpRequest(BaseModel):
    page_path: str = Field(default="/dashboard", max_length=200)
    question: str = Field(..., min_length=1, max_length=400)


@router.get("/guides")
def list_academy_guides(category: str | None = Query(default=None, max_length=40)) -> dict[str, Any]:
    items = [g.to_dict() for g in ACADEMY_GUIDES if not category or g.category == category]
    return {
        "version": ACADEMY_VERSION,
        "updated_at": LAST_UPDATED,
        "count": len(items),
        "guides": items,
        "practice_exercises": list(PRACTICE_EXERCISES),
        "available_role_tours": list(ROLE_TOURS.keys()),
    }


@router.get("/tours/{role_key}")
def get_role_tour(role_key: str) -> dict[str, Any]:
    key = role_key.strip().lower()
    tour = ROLE_TOURS.get(key) or ROLE_TOURS["owner"]
    return {
        "role": key if key in ROLE_TOURS else "owner",
        "version": ACADEMY_VERSION,
        **tour,
    }


@router.post("/contextual-help")
def contextual_help(payload: ContextualHelpRequest) -> dict[str, Any]:
    return resolve_contextual_guide(payload.page_path, payload.question)


@router.get("/manual/{slug}.pdf")
def download_academy_manual_pdf(slug: str) -> Response:
    """Generate a real downloadable PDF manual for any Academy guide (or 'general')."""
    if slug == "general":
        title = "AVENQO — Manuel utilisateur général"
        lines = [
            f"Version : {ACADEMY_VERSION} — Mis à jour : {LAST_UPDATED}",
            "11 modules ERP · 54 secteurs · 44 langues · 249 pays et territoires",
            "",
        ]
        for g in ACADEMY_GUIDES:
            lines.append(f"- {g.title_fr} ({g.target_route}) : {g.summary_fr}")
    else:
        guide = next((g for g in ACADEMY_GUIDES if g.slug == slug), None)
        if guide is None:
            raise HTTPException(status_code=404, detail="Guide introuvable")
        title = f"AVENQO Academy — {guide.title_fr}"
        lines = [
            f"Version : {ACADEMY_VERSION} — Route : {guide.target_route}",
            guide.summary_fr,
            "",
            "Étapes :",
            *[f"{i+1}. {s}" for i, s in enumerate(guide.steps_fr)],
        ]

    # Minimal valid PDF generation without external font dependencies (safe Latin-1 fallback).
    safe_title = title.encode("latin-1", "replace").decode("latin-1").replace("(", "[").replace(")", "]")
    y = 750
    stream_cmds = ["BT", "/F1 14 Tf", f"50 {y} Td", f"({safe_title}) Tj", "/F1 10 Tf"]
    y -= 28
    for line in lines[:42]:
        safe_line = line[:95].encode("latin-1", "replace").decode("latin-1").replace("(", "[").replace(")", "]")
        stream_cmds.append(f"0 -15 Td ({safe_line}) Tj")
    stream_cmds.append("ET")
    stream_bytes = "\n".join(stream_cmds).encode("latin-1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("ascii") + stream_bytes + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    buf = BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(buf.tell())
        buf.write(obj)
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))

    return Response(
        content=buf.getvalue(),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="avenqo-academy-{slug}.pdf"',
            "Cache-Control": "private, max-age=300",
        },
    )


@router.get("/progress")
def get_academy_progress(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = db.scalars(
        select(UserAcademyProgress).where(
            UserAcademyProgress.company_id == identity.user.company_id,
            UserAcademyProgress.user_id == identity.user.id,
        )
    ).all()
    return {
        "progress": [
            {
                "guide_slug": r.guide_slug,
                "tour_step": r.tour_step,
                "completed": r.completed,
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            }
            for r in rows
        ]
    }


@router.put("/progress")
def upsert_academy_progress(
    payload: AcademyProgressUpdate,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    existing = db.scalar(
        select(UserAcademyProgress).where(
            UserAcademyProgress.company_id == identity.user.company_id,
            UserAcademyProgress.user_id == identity.user.id,
            UserAcademyProgress.guide_slug == payload.guide_slug,
        )
    )
    if existing is None:
        existing = UserAcademyProgress(
            id=uuid4(),
            company_id=identity.user.company_id,
            user_id=identity.user.id,
            guide_slug=payload.guide_slug,
            tour_step=payload.tour_step,
            completed=payload.completed,
        )
        db.add(existing)
    else:
        existing.tour_step = payload.tour_step
        existing.completed = payload.completed
        existing.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {
        "ok": True,
        "guide_slug": existing.guide_slug,
        "tour_step": existing.tour_step,
        "completed": existing.completed,
    }


@router.get("/admin/summary")
def academy_admin_summary(
    _identity: CurrentIdentity = Depends(require_platform_admin),
) -> dict[str, Any]:
    """Aggregated Academy catalog metadata for Super Admin (zero private conversation exposure)."""
    return {
        "version": ACADEMY_VERSION,
        "updated_at": LAST_UPDATED,
        "guides_count": len(ACADEMY_GUIDES),
        "role_tours_count": len(ROLE_TOURS),
        "practice_exercises_count": len(PRACTICE_EXERCISES),
        "ai_credits_cost_policy": "Static guides & deterministic contextual lookup consume 0 AI credits.",
    }
