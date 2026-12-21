"""Team invitations follow the international occupation registry and reporting line."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from backend.app.core.permission_grants import grants_for_responsibility, registry_role_for_title
from backend.app.models import CompanyMembership, User, UserRole
from backend.app.services.workspace_service import WorkspaceService
from tests.backend.test_team_membership import _Mail, _company, _invite, _owner, db_session


REGISTRY = json.loads(
    (Path(__file__).resolve().parents[2] / "shared/occupations/international_occupations.json").read_text()
)


def test_every_registry_post_has_access_independent_of_a_free_title() -> None:
    titles = []
    for occupation in REGISTRY["occupations"]:
        titles.extend([occupation["fr"], occupation["en"]])
    assert len(REGISTRY["occupations"]) == 48
    for title in titles:
        assert registry_role_for_title(title) is not None, title

    office = set(grants_for_responsibility("Operations lead", UserRole.USER))
    books = set(grants_for_responsibility("Bookkeeper", UserRole.USER))
    board = set(grants_for_responsibility("Board member, read only", UserRole.ADMIN))
    deputy = set(grants_for_responsibility("Deputy director", UserRole.USER))
    unknown = set(grants_for_responsibility("Operations lead assistant", UserRole.MANAGER))

    assert "data:read" in office
    assert "users:manage" not in office
    assert "billing:manage" not in office
    assert "accounting:read" in books or any(item.startswith("accounting:") for item in books)
    assert "data:read" in board
    assert "users:manage" not in board
    assert "users:manage" in deputy
    assert "billing:manage" not in deputy
    assert unknown == {"tasks:own"}


def test_invite_uses_registry_post_and_local_mail_fixture(db_session) -> None:
    company = _company(db_session, f"post-{uuid4().hex[:8]}")
    owner = _owner(db_session, company)
    invitation, _raw, mail = _invite(
        db_session,
        owner,
        f"lead-{uuid4().hex[:8]}@example.com",
        UserRole.USER,
        "Operations lead",
    )
    assert invitation.role == UserRole.MANAGER
    assert invitation.job_title == "Operations lead"
    grants = set(json.loads(invitation.permission_grants))
    assert "data:read" in grants
    assert "users:manage" not in grants
    assert "billing:manage" not in grants
    assert mail.body


def test_manager_sees_reports_and_their_tasks_only(db_session) -> None:
    company = _company(db_session, f"hier-{uuid4().hex[:8]}")
    owner = _owner(db_session, company)
    service = WorkspaceService(db_session, _Mail())

    lead = User(
        company_id=company.id,
        first_name="Lina",
        last_name="Lead",
        email=f"lead-{uuid4().hex[:8]}@example.com",
        password_hash=owner.password_hash,
        role=UserRole.MANAGER,
        job_title="Operations lead",
        permission_grants=json.dumps(list(grants_for_responsibility("Operations lead", UserRole.MANAGER))),
        is_active=True,
    )
    clerk = User(
        company_id=company.id,
        first_name="Noe",
        last_name="Clerk",
        email=f"clerk-{uuid4().hex[:8]}@example.com",
        password_hash=owner.password_hash,
        role=UserRole.USER,
        job_title="Warehouse clerk",
        permission_grants=json.dumps(list(grants_for_responsibility("Warehouse clerk", UserRole.USER))),
        is_active=True,
    )
    outsider = User(
        company_id=company.id,
        first_name="Sam",
        last_name="Sales",
        email=f"sales-{uuid4().hex[:8]}@example.com",
        password_hash=owner.password_hash,
        role=UserRole.USER,
        job_title="Sales advisor",
        permission_grants=json.dumps(list(grants_for_responsibility("Sales advisor", UserRole.USER))),
        is_active=True,
    )
    db_session.add_all([lead, clerk, outsider])
    db_session.flush()
    db_session.add_all(
        [
            CompanyMembership(company_id=company.id, user_id=lead.id, role=UserRole.MANAGER),
            CompanyMembership(
                company_id=company.id,
                user_id=clerk.id,
                role=UserRole.USER,
                reports_to_user_id=lead.id,
            ),
            CompanyMembership(company_id=company.id, user_id=outsider.id, role=UserRole.USER),
        ]
    )
    db_session.commit()

    service.create_task(owner, assignee_user_id=clerk.id, title="Count stock", description=None, priority="medium", due_at=None)
    service.create_task(owner, assignee_user_id=outsider.id, title="Call buyer", description=None, priority="medium", due_at=None)

    visible = {card["id"] for card in service.list_team(lead)}
    assert str(clerk.id) in visible
    assert str(lead.id) in visible
    assert str(outsider.id) not in visible

    tasks = {task.title for task in service.list_tasks(lead)}
    assert "Count stock" in tasks
    assert "Call buyer" not in tasks

    clerk_tasks = {task.title for task in service.list_tasks(clerk)}
    assert clerk_tasks == {"Count stock"}
