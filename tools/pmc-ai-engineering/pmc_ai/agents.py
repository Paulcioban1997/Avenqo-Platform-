"""The 12 agent roles. Roles are prompts + path scopes; they all share the same local models."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Role:
    name: str
    mission: str
    path_prefixes: tuple[str, ...]
    can_write: bool = True


ROLES: dict[str, Role] = {r.name: r for r in (
    Role("architect", "Plan the change, split into small steps, identify files and risks. No writes.", ("docs/",), False),
    Role("backend", "FastAPI/Python changes in backend/ with tests; keep company_id from server context.", ("backend/", "tests/backend/", "services/", "shared/")),
    Role("frontend", "Next.js/TypeScript changes in web/ with tests; real features only, no mock-ups.", ("web/",)),
    Role("mobile", "Flutter/Android changes in frontend/.", ("frontend/",)),
    Role("database", "Additive Alembic migrations compatible with SQLite tests and PostgreSQL; RLS aware.", ("alembic/", "backend/app/models", "tests/security/")),
    Role("ai", "AI/voice/OCR provider logic, prompts, credits accounting.", ("backend/app/ai", "modules/", "platform_knowledge/")),
    Role("security", "Review for multi-tenant isolation, RLS, secret handling, injection. Read-only findings.", ("tests/security/",), False),
    Role("qa", "Write and run tests, never disable or skip existing ones.", ("tests/", "web/tests/", "web/__tests__/")),
    Role("devops", "CI, Docker, Railway/Render config, cron images. Sandbox only.", (".github/", "docker-compose.yml", "railway.json", "scripts/")),
    Role("review", "Final diff review against policy (no secrets, no disabled tests, scope).", (), False),
    Role("recovery", "Diagnose failed missions and propose a smaller retry (fix context, split step).", (), False),
    Role("supervisor", "Owns the queue: priorities, budgets, escalation to the owner.", (), False),
)}


def infer_role(files_hint: list[str] | None, goal: str = "") -> str:
    """Pick the role whose path scope matches most hinted files; default backend."""
    files = [f.replace("\\", "/") for f in (files_hint or [])]
    best, best_n = "", 0
    for r in ROLES.values():
        if not r.can_write or not r.path_prefixes:
            continue
        n = sum(1 for f in files if any(f.startswith(p) for p in r.path_prefixes))
        if n > best_n:
            best, best_n = r.name, n
    if best:
        return best
    g = goal.lower()
    for key, role in (("migration", "database"), ("alembic", "database"), ("frontend", "frontend"), ("next.js", "frontend"),
                      ("flutter", "mobile"), ("workflow", "devops"), ("ci ", "devops"), ("test", "qa")):
        if key in g:
            return role
    return "backend"
