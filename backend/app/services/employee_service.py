"""Cas d'usage de gestion des employés, toujours limités au tenant courant."""

from datetime import datetime, timedelta, timezone
from uuid import UUID # UUID est utilisé pour les identifiants d'employés et de tokens

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.permission_grants import (
    cap_grants,
    effective_permissions,
    encode_grants,
    grants_for_responsibility,
)
from backend.app.core.security import generate_token, hash_password, hash_token
from backend.app.models import AccountToken, AccountTokenPurpose, CompanyMembership, User, UserRole
from backend.app.schemas.employees import EmployeeCreateRequest, EmployeeUpdateRequest
from backend.app.services.account_notifications import AccountNotifier
from backend.app.services.plan_limits_service import PlanLimitsService


class EmployeeConflictError(ValueError):
    pass


class EmployeeNotFoundError(ValueError):
    pass


class EmployeePermissionError(ValueError):
    pass


class EmployeeService:
    """Administre les employés sans accepter de company_id fourni par le client."""

    def __init__(self, session: Session, notifier: AccountNotifier) -> None:
        self._session = session
        self._notifier = notifier

    def list(self, actor: User) -> list[User]:
        return list(self._session.scalars(
            select(User)
            .where(User.company_id == actor.company_id)
            .order_by(User.first_name, User.last_name)
        ))

    def create(self, actor: User, request: EmployeeCreateRequest) -> User:
        self._ensure_assignable_role(actor, request.role)
        email = str(request.email).strip().lower()
        if self._session.scalar(select(User.id).where(User.email == email)):
            raise EmployeeConflictError("Un compte utilise déjà cet email")
        PlanLimitsService(self._session).ensure_user_capacity(actor.company_id)

        employee = User(
            company_id=actor.company_id,
            first_name=request.first_name.strip(),
            last_name=request.last_name.strip(),
            email=email,
            password_hash=hash_password(request.password),
            role=request.role,
            job_title=getattr(request, "job_title", None) or "Employee",
            department=getattr(request, "department", None),
            permission_grants=encode_grants(
                cap_grants(
                    grants_for_responsibility(request.job_title, request.role),
                    effective_permissions(actor),
                )
            ),
            is_active=True,
        )
        self._session.add(employee)
        self._session.flush()
        self._session.add(CompanyMembership(
            user_id=employee.id,
            company_id=actor.company_id,
            role=employee.role,
            is_active=True,
        ))
        raw_token = generate_token()
        now = datetime.now(timezone.utc)
        self._session.add(AccountToken(
            user=employee,
            purpose=AccountTokenPurpose.EMAIL_VERIFICATION,
            token_hash=hash_token(raw_token),
            created_at=now,
            expires_at=now + timedelta(hours=24),
        ))
        self._session.commit()
        self._notifier.send_email_verification(employee.email, raw_token)
        return employee

    def update(self, actor: User, employee_id: UUID, request: EmployeeUpdateRequest) -> User:
        employee = self._session.scalar(select(User).where(
            User.id == employee_id,
            User.company_id == actor.company_id,
        ))
        if employee is None:
            raise EmployeeNotFoundError("Employé introuvable")
        if employee.role == UserRole.OWNER:
            raise EmployeePermissionError("Le propriétaire ne peut pas être modifié ici")
        if actor.role == UserRole.ADMIN and employee.role == UserRole.ADMIN:
            raise EmployeePermissionError("Seul le propriétaire peut modifier un administrateur")
        if request.role is not None:
            self._ensure_assignable_role(actor, request.role)
            employee.role = request.role
        if request.first_name is not None:
            employee.first_name = request.first_name.strip()
        if request.last_name is not None:
            employee.last_name = request.last_name.strip()
        if request.job_title is not None:
            employee.job_title = request.job_title.strip()
        if request.department is not None:
            employee.department = request.department.strip() or None
        if request.permissions is not None or request.role is not None or request.job_title is not None:
            requested = (
                tuple(request.permissions)
                if request.permissions is not None
                else grants_for_responsibility(employee.job_title, employee.role)
            )
            employee.permission_grants = encode_grants(cap_grants(requested, effective_permissions(actor)))
        if request.is_active is not None:
            if employee.id == actor.id and not request.is_active:
                raise EmployeePermissionError("Vous ne pouvez pas désactiver votre propre compte")
            if request.is_active and not employee.is_active:
                PlanLimitsService(self._session).ensure_user_capacity(actor.company_id)
            employee.is_active = request.is_active
            if not request.is_active:
                now = datetime.now(timezone.utc)
                for auth_session in employee.auth_sessions:
                    if auth_session.revoked_at is None:
                        auth_session.revoked_at = now
        # Permissions for AI, Voice and CRM are read from CompanyMembership, so a
        # demotion or deactivation must reach it in this tenant (never another).
        membership = self._session.scalar(select(CompanyMembership).where(
            CompanyMembership.user_id == employee.id,
            CompanyMembership.company_id == actor.company_id,
        ))
        if membership is not None:
            if request.role is not None:
                membership.role = employee.role
            if request.is_active is not None:
                membership.is_active = employee.is_active
            if "reports_to_user_id" in request.model_fields_set:
                membership.reports_to_user_id = self._validated_manager(
                    actor.company_id, employee.id, request.reports_to_user_id
                )
        self._session.commit()
        if (
            request.permissions is not None
            or request.role is not None
            or request.job_title is not None
            or request.is_active is not None
        ):
            from backend.app.core.cache import tenant_cache

            tenant_cache.invalidate_tenant(actor.company_id)
        return employee

    def reports_to_user_id(self, company_id: UUID, user_id: UUID) -> UUID | None:
        membership = self._session.scalar(select(CompanyMembership).where(
            CompanyMembership.user_id == user_id,
            CompanyMembership.company_id == company_id,
        ))
        return membership.reports_to_user_id if membership is not None else None

    def _validated_manager(self, company_id: UUID, employee_id: UUID, manager_id: UUID | None) -> UUID | None:
        if manager_id is None:
            return None
        if manager_id == employee_id:
            raise EmployeePermissionError("Un employé ne peut pas se rapporter à lui-même")
        manager = self._session.scalar(select(User).where(
            User.id == manager_id,
            User.company_id == company_id,
            User.is_active.is_(True),
        ))
        if manager is None:
            raise EmployeeNotFoundError("Responsable introuvable dans cette entreprise")
        seen = {employee_id}
        current = manager_id
        while current is not None:
            if current in seen:
                raise EmployeePermissionError("La hiérarchie ne peut pas former un cycle")
            seen.add(current)
            membership = self._session.scalar(select(CompanyMembership).where(
                CompanyMembership.user_id == current,
                CompanyMembership.company_id == company_id,
            ))
            current = membership.reports_to_user_id if membership is not None else None
        return manager_id

    @staticmethod
    def _ensure_assignable_role(actor: User, role: UserRole) -> None:
        if role == UserRole.OWNER:
            raise EmployeePermissionError("Le rôle propriétaire ne peut pas être attribué")
        if role == UserRole.ADMIN and actor.role != UserRole.OWNER:
            raise EmployeePermissionError("Seul le propriétaire peut attribuer le rôle administrateur")