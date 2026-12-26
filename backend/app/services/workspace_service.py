"""Responsabilités, tâches, invitations et guidance personnelle — scopés au tenant."""

from __future__ import annotations

import secrets

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.permission_grants import (
    cap_grants,
    effective_permissions,
    encode_grants,
    grants_for_responsibility,
    registry_role_for_title,
    tasks_for_responsibility,
)
from backend.app.core.security import generate_token, hash_password, hash_token
from backend.app.models.company_module import company_module_is_active
from backend.app.models import (
    AuthSession,
    Company,
    CompanyMembership,
    CompanyModule,
    EmployeeEmailCorrection,
    EmployeeInvitation,
    EmployeeResponsibility,
    EmployeeTask,
    Module,
    User,
    UserRole,
)
from backend.app.config.settings import get_settings
from backend.app.services.account_notifications import AccountNotifier, mailbox_delivery
from backend.app.services.plan_limits_service import PlanLimitReached, PlanLimitsService


class WorkspaceError(ValueError):
    pass


class MailNotConfigured(WorkspaceError):
    def __init__(self, missing: list[str]) -> None:
        self.missing = missing
        names = ", ".join(missing) or "SMTP_HOST"
        super().__init__(f"Livraison email impossible. Réglages manquants : {names}")


class WorkspaceService:
    def __init__(self, session: Session, notifier: AccountNotifier | None = None) -> None:
        self._session = session
        self._notifier = notifier

    def _user_in_company(self, company_id: UUID, user_id: UUID) -> User:
        user = self._session.scalar(select(User).where(User.id == user_id, User.company_id == company_id))
        if user is None:
            raise WorkspaceError("Employé introuvable dans cette entreprise")
        return user

    def list_team(self, actor: User) -> list[dict]:
        users = list(
            self._session.scalars(
                select(User).where(User.company_id == actor.company_id).order_by(User.first_name, User.last_name)
            )
        )
        responsibilities = list(
            self._session.scalars(
                select(EmployeeResponsibility).where(EmployeeResponsibility.company_id == actor.company_id)
            )
        )
        by_user: dict[UUID, list[EmployeeResponsibility]] = {}
        for row in responsibilities:
            by_user.setdefault(row.user_id, []).append(row)
        visible = [user for user in users if user.id in self._visible_user_ids(actor)]
        return [self._team_card(user, by_user.get(user.id, [])) for user in visible]

    def org_chart(self, actor: User) -> dict:
        company = self._session.get(Company, actor.company_id)
        members = self.list_team(actor)
        departments: dict[str, list[dict]] = {}
        for member in members:
            departments.setdefault(member.get("department") or "Sans département", []).append(member)
        return {
            "company_id": str(actor.company_id),
            "company_name": company.name if company else "",
            "departments": [
                {"name": name, "members": people} for name, people in sorted(departments.items())
            ],
        }

    def assign_profile(self, actor: User, employee_id: UUID, *, job_title: str | None, department: str | None) -> User:
        if "users:manage" not in effective_permissions(actor):
            raise WorkspaceError("Permission insuffisante")
        employee = self._user_in_company(actor.company_id, employee_id)
        if job_title is not None:
            employee.job_title = job_title.strip() or employee.job_title
        if department is not None:
            employee.department = department.strip() or None
        self._session.commit()
        return employee

    def list_responsibilities(self, actor: User, user_id: UUID | None = None) -> list[EmployeeResponsibility]:
        query = select(EmployeeResponsibility).where(EmployeeResponsibility.company_id == actor.company_id)
        target = user_id or actor.id
        if "users:manage" not in effective_permissions(actor) and target != actor.id:
            raise WorkspaceError("Permission insuffisante")
        query = query.where(EmployeeResponsibility.user_id == target).order_by(EmployeeResponsibility.created_at.desc())
        return list(self._session.scalars(query))

    def add_responsibility(self, actor: User, user_id: UUID, title: str, description: str | None) -> EmployeeResponsibility:
        if "users:manage" not in effective_permissions(actor):
            raise WorkspaceError("Permission insuffisante")
        self._user_in_company(actor.company_id, user_id)
        row = EmployeeResponsibility(
            company_id=actor.company_id,
            user_id=user_id,
            title=title.strip(),
            description=(description or "").strip() or None,
            assigned_by_user_id=actor.id,
        )
        self._session.add(row)
        self._session.commit()
        return row

    def list_tasks(self, actor: User, *, mine: bool = False) -> list[EmployeeTask]:
        query = select(EmployeeTask).where(EmployeeTask.company_id == actor.company_id)
        if mine:
            query = query.where(EmployeeTask.assignee_user_id == actor.id)
        elif "users:manage" not in effective_permissions(actor):
            query = query.where(EmployeeTask.assignee_user_id.in_(self._task_scope_user_ids(actor)))
        return list(self._session.scalars(query.order_by(EmployeeTask.due_at.is_(None), EmployeeTask.due_at, EmployeeTask.created_at)))

    def create_task(
        self,
        actor: User,
        *,
        assignee_user_id: UUID,
        title: str,
        description: str | None,
        priority: str,
        due_at: datetime | None,
    ) -> EmployeeTask:
        if actor.role == UserRole.VIEWER:
            raise WorkspaceError("Permission insuffisante")
        self._user_in_company(actor.company_id, assignee_user_id)
        if assignee_user_id != actor.id and assignee_user_id not in self._task_scope_user_ids(actor):
            raise WorkspaceError("Vous ne pouvez attribuer une tâche qu'à vous-même ou à un membre de votre équipe")
        row = EmployeeTask(
            company_id=actor.company_id,
            assignee_user_id=assignee_user_id,
            created_by_user_id=actor.id,
            title=title.strip(),
            description=(description or "").strip() or None,
            priority=priority if priority in {"low", "medium", "high"} else "medium",
            due_at=due_at,
        )
        self._session.add(row)
        self._session.commit()
        return row

    def complete_task(self, actor: User, task_id: UUID) -> EmployeeTask:
        task = self._session.scalar(
            select(EmployeeTask).where(EmployeeTask.id == task_id, EmployeeTask.company_id == actor.company_id)
        )
        if task is None:
            raise WorkspaceError("Tâche introuvable")
        if task.assignee_user_id != actor.id and task.assignee_user_id not in self._task_scope_user_ids(actor):
            raise WorkspaceError("Permission insuffisante")
        task.status = "done"
        task.completed_at = datetime.now(timezone.utc)
        self._session.commit()
        return task

    def invite(self, actor: User, email: str, role: UserRole, job_title: str, department: str | None) -> EmployeeInvitation:
        if "users:manage" not in effective_permissions(actor):
            raise WorkspaceError("Permission insuffisante")
        registry_role = registry_role_for_title(job_title)
        if registry_role is not None:
            role = registry_role
        if role == UserRole.OWNER:
            raise WorkspaceError("Le rôle propriétaire ne peut pas être attribué")
        PlanLimitsService(self._session).ensure_user_capacity(actor.company_id)
        ready, missing = mailbox_delivery(self._notifier, get_settings())
        if not ready or self._notifier is None or not hasattr(self._notifier, "send_transactional"):
            raise MailNotConfigured(missing)
        normalized = email.strip().lower()
        existing_user = self._session.scalar(select(User).where(User.email == normalized))
        if existing_user is not None and existing_user.company_id != actor.company_id:
            raise WorkspaceError("Cette adresse appartient déjà à une autre entreprise")
        if existing_user is not None:
            raise WorkspaceError(
                f"{existing_user.first_name} {existing_user.last_name} a déjà un accès avec cette adresse. "
                "Une invitation ne modifie pas un compte existant. Utilisez un autre courriel."
            )
        granted = encode_grants(
            cap_grants(grants_for_responsibility(job_title, role), effective_permissions(actor))
        )
        existing = self._session.scalar(
            select(EmployeeInvitation).where(
                EmployeeInvitation.company_id == actor.company_id,
                EmployeeInvitation.email == normalized,
                EmployeeInvitation.accepted_at.is_(None),
                EmployeeInvitation.revoked_at.is_(None),
            )
        )
        raw = generate_token()
        code = f"{secrets.randbelow(90000000) + 10000000}"
        salt = secrets.token_hex(16)
        code_h = hash_token(f"{code}:{salt}")
        now = datetime.now(timezone.utc)
        if existing is None:
            invitation = EmployeeInvitation(
                company_id=actor.company_id,
                invited_by_user_id=actor.id,
                email=normalized,
                role=role.value,
                job_title=job_title.strip() or "Employee",
                department=department,
                permission_grants=granted,
                token_hash=hash_token(raw),
                code_hash=code_h,
                code_salt=salt,
                failed_attempts=0,
                expires_at=now + timedelta(hours=24),
            )
            self._session.add(invitation)
        else:
            invitation = existing
            invitation.invited_by_user_id = actor.id
            invitation.role = role.value
            invitation.job_title = job_title.strip() or invitation.job_title
            invitation.department = department
            invitation.permission_grants = granted
            invitation.token_hash = hash_token(raw)
            invitation.code_hash = code_h
            invitation.code_salt = salt
            invitation.failed_attempts = 0
            invitation.expires_at = now + timedelta(hours=24)
        self._session.flush()
        origin = get_settings().public_frontend_origin()
        link = f"{origin}/join?token={raw}"
        company_name = actor.company.name if actor.company is not None else "votre entreprise"
        title = invitation.job_title
        text_body = "\n".join(
            (
                f"Vous êtes invité à rejoindre {company_name} comme {title}.",
                "Ce code ouvre uniquement l'espace de cette entreprise.",
                "Entrez votre courriel, ce code, puis choisissez votre mot de passe.",
                link,
                f"Code d'accès: {code}",
            )
        )
        html_body = (
            f"<p>Vous êtes invité à rejoindre {company_name} comme {title}.</p>"
            "<p>Ce code ouvre uniquement l'espace de cette entreprise. "
            "Entrez votre courriel, le code, puis choisissez votre mot de passe.</p>"
            f'<p><a href="{link}">Ouvrir {company_name}</a></p>'
            f"<p>Code d'accès : <strong>{code}</strong></p>"
        )
        from backend.app.services.account_notifications import sandbox_mail_company_id, sandbox_mail_session

        company_token = sandbox_mail_company_id.set(str(actor.company_id))
        session_token = sandbox_mail_session.set(self._session)
        try:
            try:
                self._notifier.send_transactional(  # type: ignore[union-attr]
                    normalized,
                    "Invitation Avenqo",
                    text_body,
                    html_body,
                )
            except TypeError:
                self._notifier.send_transactional(  # type: ignore[union-attr]
                    normalized,
                    "Invitation Avenqo",
                    text_body,
                )
        except Exception:
            self._session.rollback()
            raise MailNotConfigured(missing) from None
        finally:
            sandbox_mail_company_id.reset(company_token)
            sandbox_mail_session.reset(session_token)
        self._session.commit()
        invitation._raw_token = raw  # type: ignore[attr-defined]
        invitation._raw_code = code  # type: ignore[attr-defined]
        return invitation


    def invite_bulk(
        self, actor: User, emails: list[str], role: UserRole, job_title: str, department: str | None
    ) -> list[EmployeeInvitation]:
        invitations = []
        for email in emails:
            if not email or not email.strip():
                continue
            invitations.append(self.invite(actor, email.strip(), role, job_title, department))
        return invitations

    def preview_invitation(
        self,
        token: str | None = None,
        *,
        code: str | None = None,
        email: str | None = None,
    ) -> dict[str, str]:
        invitation = self._find_invitation(token, code=code, email=email, consume_failure=True)
        self._assert_invitation_open(invitation)
        company = self._session.get(Company, invitation.company_id)
        member = self._session.scalar(select(User).where(User.email == invitation.email))
        same_company = member is not None and member.company_id == invitation.company_id
        return {
            "company_name": company.name if company is not None else "",
            "job_title": invitation.job_title,
            "department": invitation.department or "",
            "already_member": "yes" if same_company else "",
            "member_name": f"{member.first_name} {member.last_name}".strip() if same_company and member is not None else "",
            "member_title": member.job_title if same_company and member is not None else "",
        }

    def revoke_invitation(self, actor: User, invitation_id: UUID) -> EmployeeInvitation:
        if "users:manage" not in effective_permissions(actor):
            raise WorkspaceError("Permission insuffisante")
        invitation = self._session.get(EmployeeInvitation, invitation_id)
        if invitation is None or invitation.company_id != actor.company_id:
            raise WorkspaceError("Invitation introuvable")
        if invitation.accepted_at is not None:
            raise WorkspaceError("Cette invitation est déjà utilisée")
        invitation.revoked_at = datetime.now(timezone.utc)
        self._session.commit()
        return invitation

    def request_email_correction(self, actor: User, user_id: UUID, new_email: str) -> EmployeeEmailCorrection:
        """Le propriétaire propose une adresse. Le compte ne change qu'après confirmation."""

        if actor.role != UserRole.OWNER:
            raise WorkspaceError("Seul le propriétaire peut corriger une adresse")
        target = self._user_in_company(actor.company_id, user_id)
        if target.id == actor.id or target.role == UserRole.OWNER:
            raise WorkspaceError("Le propriétaire conserve sa propre adresse")
        normalized = new_email.strip().lower()
        if normalized == target.email.strip().lower():
            raise WorkspaceError("Cette adresse est déjà celle de ce compte")
        taken = self._session.scalar(select(User).where(User.email == normalized))
        if taken is not None and taken.company_id == actor.company_id:
            raise WorkspaceError(
                f"Cette adresse appartient déjà à {taken.first_name} {taken.last_name} dans cette entreprise."
            )
        releasing_user_id = None if taken is None else taken.id
        ready, missing = mailbox_delivery(self._notifier, get_settings())
        if not ready or self._notifier is None or not hasattr(self._notifier, "send_transactional"):
            raise MailNotConfigured(missing)
        now = datetime.now(timezone.utc)
        for older in self._session.scalars(
            select(EmployeeEmailCorrection).where(
                EmployeeEmailCorrection.user_id == target.id,
                EmployeeEmailCorrection.confirmed_at.is_(None),
                EmployeeEmailCorrection.revoked_at.is_(None),
            )
        ):
            older.revoked_at = now
        raw = generate_token()
        code = f"{secrets.randbelow(90000000) + 10000000}"
        salt = secrets.token_hex(16)
        correction = EmployeeEmailCorrection(
            company_id=actor.company_id,
            user_id=target.id,
            requested_by_user_id=actor.id,
            releasing_user_id=releasing_user_id,
            old_email=target.email.strip().lower(),
            new_email=normalized,
            token_hash=hash_token(raw),
            code_hash=hash_token(f"{code}:{salt}"),
            code_salt=salt,
            failed_attempts=0,
            expires_at=now + timedelta(hours=24),
        )
        self._session.add(correction)
        self._session.flush()
        company_name = actor.company.name if actor.company is not None else "votre entreprise"
        origin = get_settings().public_frontend_origin()
        link = f"{origin}/confirm-email?token={raw}"
        if taken is None:
            text_lines = (
                f"Confirmez cette adresse pour {target.first_name} {target.last_name}, {target.job_title}, chez {company_name}.",
                "Le compte, le poste et les droits restent les mêmes.",
                "Aucune autre entreprise n'est modifiée.",
            )
            html_intro = (
                f"<p>Confirmez cette adresse pour {target.first_name} {target.last_name}, "
                f"{target.job_title}, chez {company_name}.</p>"
                "<p>Le compte, le poste et les droits restent les mêmes. "
                "Aucune autre entreprise n'est modifiée.</p>"
            )
        else:
            taken_company = taken.company.name if taken.company is not None else "une autre entreprise"
            text_lines = (
                f"Cette adresse est déjà le compte de {taken.first_name} {taken.last_name}, {taken.job_title}, chez {taken_company}.",
                f"{company_name} demande de l'utiliser pour {target.first_name} {target.last_name}, {target.job_title}.",
                "Les deux entreprises restent séparées. Les postes et les droits ne changent pas.",
                "Pour confirmer, choisissez une adresse de remplacement pour le compte qui libère celle-ci.",
            )
            html_intro = (
                f"<p>Cette adresse est déjà le compte de {taken.first_name} {taken.last_name}, "
                f"{taken.job_title}, chez {taken_company}.</p>"
                f"<p>{company_name} demande de l'utiliser pour {target.first_name} {target.last_name}, "
                f"{target.job_title}.</p>"
                "<p>Les deux entreprises restent séparées. Les postes et les droits ne changent pas. "
                "Pour confirmer, choisissez une adresse de remplacement pour le compte qui libère celle-ci.</p>"
            )
        text_body = "\n".join(
            (
                *text_lines,
                "Cette confirmation est valable 24 heures et ne sert qu'une fois.",
                link,
                f"Code de confirmation: {code}",
            )
        )
        html_body = (
            html_intro
            + f'<p><a href="{link}">Confirmer cette adresse</a></p>'
            + f"<p>Code de confirmation : <strong>{code}</strong>. "
            + "Il est valable 24 heures et ne sert qu'une fois.</p>"
        )
        from backend.app.services.account_notifications import sandbox_mail_company_id, sandbox_mail_session

        company_token = sandbox_mail_company_id.set(str(actor.company_id))
        session_token = sandbox_mail_session.set(self._session)
        try:
            try:
                self._notifier.send_transactional(normalized, "Confirmez votre adresse Avenqo", text_body, html_body)
            except TypeError:
                self._notifier.send_transactional(normalized, "Confirmez votre adresse Avenqo", text_body)
        except Exception:
            self._session.rollback()
            raise MailNotConfigured(missing) from None
        finally:
            sandbox_mail_company_id.reset(company_token)
            sandbox_mail_session.reset(session_token)
        self._session.commit()
        correction._raw_token = raw  # type: ignore[attr-defined]
        correction._raw_code = code  # type: ignore[attr-defined]
        return correction

    def confirm_email_correction(
        self,
        token: str | None = None,
        *,
        code: str | None = None,
        email: str | None = None,
        replacement_email: str | None = None,
    ) -> tuple[User, EmployeeInvitation | None]:
        """Applique l'adresse confirmée sans déplacer le compte ni changer ses droits."""

        correction = self._find_correction(token, code=code, email=email, consume_failure=True)
        self._assert_correction_open(correction)
        try:
            locked = self._session.get(EmployeeEmailCorrection, correction.id, with_for_update=True)
        except Exception:
            self._session.rollback()
            correction = self._find_correction(token, code=code, email=email, consume_failure=False)
            locked = self._session.get(EmployeeEmailCorrection, correction.id)
        if locked is None:
            raise WorkspaceError("Confirmation invalide ou expirée")
        self._assert_correction_open(locked)
        holder = self._session.get(User, locked.releasing_user_id) if locked.releasing_user_id else None
        taken = self._session.scalar(select(User).where(User.email == locked.new_email))
        if taken is not None and (holder is None or taken.id != holder.id):
            self._session.rollback()
            raise WorkspaceError("Cette adresse appartient déjà à un autre compte")
        if holder is not None:
            replacement = (replacement_email or "").strip().lower()
            if not replacement:
                self._session.rollback()
                raise WorkspaceError("Indiquez une adresse de remplacement pour le compte qui libère cette adresse")
            if replacement == locked.new_email or self._session.scalar(select(User).where(User.email == replacement)) is not None:
                self._session.rollback()
                raise WorkspaceError("Cette adresse de remplacement appartient déjà à un autre compte")
            if holder.email.strip().lower() != locked.new_email or holder.company_id == locked.company_id:
                self._session.rollback()
                raise WorkspaceError("Cette confirmation ne correspond plus à ce compte")
        user = self._session.get(User, locked.user_id)
        if user is None or user.company_id != locked.company_id or not user.is_active:
            self._session.rollback()
            raise WorkspaceError("Confirmation invalide ou expirée")
        if user.email.strip().lower() != locked.old_email:
            self._session.rollback()
            raise WorkspaceError("Cette confirmation ne correspond plus à ce compte")
        kept = (
            user.company_id,
            user.role,
            user.job_title,
            user.permission_grants,
            user.password_hash,
            user.first_name,
            user.last_name,
        )
        old_email = user.email
        now = datetime.now(timezone.utc)
        holder_kept = None
        if holder is not None:
            holder_kept = (
                holder.company_id,
                holder.role,
                holder.job_title,
                holder.permission_grants,
                holder.password_hash,
                holder.first_name,
                holder.last_name,
            )
            holder.email = (replacement_email or "").strip().lower()
            self._session.flush()
            for auth_session in self._session.scalars(
                select(AuthSession).where(AuthSession.user_id == holder.id, AuthSession.revoked_at.is_(None))
            ):
                auth_session.revoked_at = now
        user.email = locked.new_email
        for auth_session in self._session.scalars(
            select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        ):
            auth_session.revoked_at = now
        pending = list(
            self._session.scalars(
                select(EmployeeInvitation)
                .where(
                    EmployeeInvitation.company_id == locked.company_id,
                    EmployeeInvitation.email == old_email.strip().lower(),
                    EmployeeInvitation.accepted_at.is_(None),
                    EmployeeInvitation.revoked_at.is_(None),
                )
                .order_by(EmployeeInvitation.created_at.desc())
            )
        )
        reissue = None if not pending else (pending[0].role, pending[0].job_title, pending[0].department)
        for invitation in pending:
            invitation.revoked_at = now
        locked.confirmed_at = now
        if (
            user.company_id != kept[0]
            or user.role != kept[1]
            or user.job_title != kept[2]
            or user.permission_grants != kept[3]
            or user.password_hash != kept[4]
            or user.first_name != kept[5]
            or user.last_name != kept[6]
            or (
                holder is not None
                and holder_kept is not None
                and (
                    holder.company_id != holder_kept[0]
                    or holder.role != holder_kept[1]
                    or holder.job_title != holder_kept[2]
                    or holder.permission_grants != holder_kept[3]
                    or holder.password_hash != holder_kept[4]
                    or holder.first_name != holder_kept[5]
                    or holder.last_name != holder_kept[6]
                )
            )
        ):
            self._session.rollback()
            raise WorkspaceError("La correction ne peut pas modifier le compte")
        self._session.commit()
        reissued: EmployeeInvitation | None = None
        requester = self._session.get(User, locked.requested_by_user_id)
        if reissue is not None and requester is not None and requester.role == UserRole.OWNER and requester.company_id == user.company_id:
            try:
                reissued = self.invite(requester, old_email, UserRole(reissue[0]), reissue[1], reissue[2])
            except (WorkspaceError, PlanLimitReached):
                reissued = None
        return user, reissued

    def preview_email_correction(self, token: str) -> dict[str, str]:
        correction = self._find_correction(token, code=None, email=None, consume_failure=False)
        self._assert_correction_open(correction)
        user = self._session.get(User, correction.user_id)
        company = self._session.get(Company, correction.company_id)
        if user is None or user.company_id != correction.company_id:
            raise WorkspaceError("Confirmation invalide ou expirée")
        holder = self._session.get(User, correction.releasing_user_id) if correction.releasing_user_id else None
        holder_company = self._session.get(Company, holder.company_id) if holder is not None else None
        return {
            "company_name": company.name if company is not None else "",
            "first_name": user.first_name,
            "last_name": user.last_name,
            "job_title": user.job_title,
            "release_required": "yes" if holder is not None else "",
            "release_name": f"{holder.first_name} {holder.last_name}".strip() if holder is not None else "",
            "release_company": holder_company.name if holder_company is not None else "",
        }

    def pending_invitations(self, actor: User) -> list[EmployeeInvitation]:
        if "users:manage" not in effective_permissions(actor):
            return []
        now = datetime.now(timezone.utc)
        rows = list(
            self._session.scalars(
                select(EmployeeInvitation).where(
                    EmployeeInvitation.company_id == actor.company_id,
                    EmployeeInvitation.accepted_at.is_(None),
                    EmployeeInvitation.revoked_at.is_(None),
                )
            )
        )
        open_rows = []
        for row in rows:
            expires = row.expires_at
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            if expires > now:
                open_rows.append(row)
        return open_rows

    def accept_invitation(
        self,
        token: str | None,
        first_name: str,
        last_name: str,
        password: str,
        *,
        code: str | None = None,
        email: str | None = None,
    ) -> User:
        invitation = self._find_invitation(token, code=code, email=email, consume_failure=True)
        self._assert_invitation_open(invitation)
        try:
            locked = self._session.get(EmployeeInvitation, invitation.id, with_for_update=True)
        except Exception:
            self._session.rollback()
            invitation = self._find_invitation(token, code=code, email=email, consume_failure=False)
            locked = self._session.get(EmployeeInvitation, invitation.id)
        if locked is None:
            raise WorkspaceError("Invitation invalide ou expirée")
        self._assert_invitation_open(locked)
        now = datetime.now(timezone.utc)
        existing = self._session.scalar(select(User).where(User.email == locked.email))
        if existing is not None:
            held_name = f"{existing.first_name} {existing.last_name}".strip()
            other_company = existing.company_id != locked.company_id
            self._session.rollback()
            if other_company:
                raise WorkspaceError("Cette adresse appartient déjà à une autre entreprise")
            raise WorkspaceError(
                f"Ce courriel appartient déjà à {held_name}. "
                "Une invitation ne modifie pas un compte existant. Utilisez le courriel de la personne."
            )
        PlanLimitsService(self._session).ensure_user_capacity(locked.company_id, adding=0)
        user = User(
            company_id=locked.company_id,
            first_name=first_name.strip(),
            last_name=last_name.strip(),
            email=locked.email,
            password_hash=hash_password(password),
            role=UserRole(locked.role),
            job_title=locked.job_title,
            department=locked.department,
            permission_grants=locked.permission_grants
            or encode_grants(grants_for_responsibility(locked.job_title, locked.role)),
            is_active=True,
            email_verified_at=now,
        )
        self._session.add(user)
        self._session.flush()
        self._session.add(
            CompanyMembership(
                user_id=user.id,
                company_id=locked.company_id,
                role=user.role,
                is_active=True,
            )
        )
        self._assign_job_tasks(user, locked)
        # Phase 9: Persist personalized EmployeeWorkspaceProfile from invitation payload
        if getattr(locked, "workspace_profile_json", None):
            from backend.app.models.workspace import EmployeeWorkspaceProfile

            self._session.add(
                EmployeeWorkspaceProfile(
                    company_id=locked.company_id,
                    user_id=user.id,
                    job_title=locked.job_title,
                    occupation_code=getattr(locked, "occupation_code", None),
                    department=locked.department,
                    workplace=getattr(locked, "workplace", None),
                    manager_user_id=getattr(locked, "manager_user_id", None),
                    responsibilities_json=getattr(locked, "responsibilities_json", None),
                    recurring_missions_json=getattr(locked, "recurring_missions_json", None),
                    work_schedule_json=getattr(locked, "work_schedule_json", None),
                    data_scope_json=getattr(locked, "data_scope_json", None),
                    workspace_layout_json=getattr(locked, "workspace_profile_json", None),
                    ai_proposed_json=getattr(locked, "workspace_profile_json", None),
                    approved_by_user_id=locked.invited_by_user_id,
                    approved_at=now,
                )
            )
        locked.accepted_at = now
        try:
            self._session.commit()
        except IntegrityError:
            self._session.rollback()
            raise WorkspaceError("Invitation invalide ou expirée") from None
        return user

    def _assign_job_tasks(self, user: User, invitation: EmployeeInvitation) -> None:
        """Pose les tâches du poste dans l'entreprise qui a émis le code, et nulle part ailleurs."""

        if user.company_id != invitation.company_id:
            raise WorkspaceError("Le code d'accès ne correspond pas à cette entreprise")
        existing = set(
            self._session.scalars(
                select(EmployeeTask.title).where(
                    EmployeeTask.company_id == invitation.company_id,
                    EmployeeTask.assignee_user_id == user.id,
                )
            )
        )
        for title in tasks_for_responsibility(invitation.job_title):
            if title in existing:
                continue
            self._session.add(
                EmployeeTask(
                    company_id=invitation.company_id,
                    assignee_user_id=user.id,
                    created_by_user_id=invitation.invited_by_user_id,
                    title=title,
                    priority="medium",
                    status="open",
                )
            )

    def _find_invitation(
        self,
        token: str | None,
        *,
        code: str | None,
        email: str | None,
        consume_failure: bool,
    ) -> EmployeeInvitation:
        now = datetime.now(timezone.utc)
        if self._session.get_bind().dialect.name == "postgresql":
            from sqlalchemy import text as sa_text
            from backend.app.services.tenant_rls import apply_tenant_rls

            lookup_hash = hash_token(token) if token else None
            lookup_email = email.strip().lower() if email else None
            resolved_cid = self._session.execute(
                sa_text("SELECT public.avenqo_resolve_invitation_company_id(:th, :em)"),
                {"th": lookup_hash, "em": lookup_email},
            ).scalar()
            if resolved_cid is not None:
                cid_uuid = resolved_cid if isinstance(resolved_cid, UUID) else UUID(str(resolved_cid))
                apply_tenant_rls(self._session, cid_uuid)
        if code and email:
            normalized_email = email.strip().lower()
            rows = list(
                self._session.scalars(
                    select(EmployeeInvitation)
                    .where(EmployeeInvitation.email == normalized_email)
                    .order_by(EmployeeInvitation.created_at.desc())
                )
            )
            open_rows = [
                row for row in rows if row.accepted_at is None and row.revoked_at is None
            ]
            if not open_rows:
                raise WorkspaceError("Aucune invitation active trouvée pour cet email")
            for row in open_rows:
                if (row.failed_attempts or 0) >= 5:
                    row.revoked_at = now
                    self._session.commit()
                    raise WorkspaceError("Nombre maximal de tentatives dépassé. Invitation révoquée par sécurité.")
            supplied = code.strip()
            for row in open_rows:
                expected_hash = hash_token(f"{supplied}:{row.code_salt or ''}")
                stored = row.code_hash or ""
                if stored and len(stored) == len(expected_hash) and secrets.compare_digest(stored, expected_hash):
                    return row
            if consume_failure:
                for row in open_rows:
                    row.failed_attempts = (row.failed_attempts or 0) + 1
                    if row.failed_attempts >= 5:
                        row.revoked_at = now
                self._session.commit()
                remaining = max(0, 5 - (open_rows[0].failed_attempts or 0))
                raise WorkspaceError(f"Code d'invitation incorrect. {remaining} tentative(s) restante(s).")
            raise WorkspaceError("Invitation invalide ou expirée")
        if token:
            invitation = self._session.scalar(
                select(EmployeeInvitation).where(EmployeeInvitation.token_hash == hash_token(token))
            )
            if invitation is None:
                raise WorkspaceError("Invitation invalide ou expirée")
            return invitation
        raise WorkspaceError("Jeton ou code d'invitation requis")

    def _find_correction(
        self,
        token: str | None,
        *,
        code: str | None,
        email: str | None,
        consume_failure: bool,
    ) -> EmployeeEmailCorrection:
        now = datetime.now(timezone.utc)
        if code and email:
            normalized = email.strip().lower()
            rows = list(
                self._session.scalars(
                    select(EmployeeEmailCorrection)
                    .where(EmployeeEmailCorrection.new_email == normalized)
                    .order_by(EmployeeEmailCorrection.created_at.desc())
                )
            )
            open_rows = [row for row in rows if row.confirmed_at is None and row.revoked_at is None]
            if not open_rows:
                raise WorkspaceError("Aucune confirmation active pour cette adresse")
            for row in open_rows:
                if (row.failed_attempts or 0) >= 5:
                    row.revoked_at = now
                    self._session.commit()
                    raise WorkspaceError("Nombre maximal de tentatives dépassé. Confirmation révoquée par sécurité.")
            supplied = code.strip()
            for row in open_rows:
                expected_hash = hash_token(f"{supplied}:{row.code_salt or ''}")
                stored = row.code_hash or ""
                if stored and len(stored) == len(expected_hash) and secrets.compare_digest(stored, expected_hash):
                    return row
            if consume_failure:
                for row in open_rows:
                    row.failed_attempts = (row.failed_attempts or 0) + 1
                    if row.failed_attempts >= 5:
                        row.revoked_at = now
                self._session.commit()
                remaining = max(0, 5 - (open_rows[0].failed_attempts or 0))
                raise WorkspaceError(f"Code de confirmation incorrect. {remaining} tentative(s) restante(s).")
            raise WorkspaceError("Confirmation invalide ou expirée")
        if token:
            row = self._session.scalar(
                select(EmployeeEmailCorrection).where(EmployeeEmailCorrection.token_hash == hash_token(token))
            )
            if row is None:
                raise WorkspaceError("Confirmation invalide ou expirée")
            return row
        raise WorkspaceError("Jeton ou code de confirmation requis")

    @staticmethod
    def _assert_correction_open(correction: EmployeeEmailCorrection) -> None:
        now = datetime.now(timezone.utc)
        expires = correction.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if correction.confirmed_at is not None or correction.revoked_at is not None or expires <= now:
            raise WorkspaceError("Confirmation invalide ou expirée")

    @staticmethod
    def _assert_invitation_open(invitation: EmployeeInvitation) -> None:
        now = datetime.now(timezone.utc)
        expires = invitation.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if invitation.accepted_at is not None or invitation.revoked_at is not None or expires <= now:
            raise WorkspaceError("Invitation invalide ou expirée")

    def personal_briefing(self, actor: User) -> dict:
        now = datetime.now(timezone.utc)
        tasks = self.list_tasks(actor, mine=True)
        open_tasks = [task for task in tasks if task.status != "done"]
        overdue = [task for task in open_tasks if task.due_at is not None and task.due_at < now]
        due_today = [
            task
            for task in open_tasks
            if task.due_at is not None and task.due_at.date() == now.date()
        ]
        modules = [
            code
            for code in self._session.scalars(
                select(Module.code)
                .join(CompanyModule, CompanyModule.module_id == Module.id)
                .where(
                    CompanyModule.company_id == actor.company_id,
                    company_module_is_active(),
                )
            )
            if self._module_visible(actor, code)
        ]
        responsibilities = self.list_responsibilities(actor, actor.id)
        recommendations = []
        if overdue:
            recommendations.append(f"{len(overdue)} tâche(s) en retard à traiter en priorité.")
        if due_today:
            recommendations.append(f"{len(due_today)} échéance(s) aujourd'hui.")
        if not responsibilities and actor.role != UserRole.OWNER:
            recommendations.append("Aucune responsabilité n'est encore attribuée. Demandez-les à votre gestionnaire.")
        if not modules:
            recommendations.append("Aucun module métier n'est encore activé pour cette entreprise.")
        return {
            "user_id": str(actor.id),
            "company_id": str(actor.company_id),
            "first_name": actor.first_name,
            "job_title": actor.job_title,
            "department": actor.department,
            "role": actor.role.value,
            "company_name": actor.company.name if actor.company is not None else "",
            "permissions": list(effective_permissions(actor)),
            "modules": modules,
            "responsibilities": [
                {"id": str(row.id), "title": row.title, "description": row.description} for row in responsibilities
            ],
            "open_tasks": [self._task_payload(task) for task in open_tasks],
            "overdue_tasks": [self._task_payload(task) for task in overdue],
            "today_tasks": [self._task_payload(task) for task in due_today],
            "recommendations": recommendations,
            "generated_at": now.isoformat(),
        }

    def answer_question(self, actor: User, question: str, *, confirm_token: str | None = None) -> dict:
        briefing = self.personal_briefing(actor)
        text = (question or "").strip()
        if len(text) < 3:
            raise WorkspaceError("Question trop courte")
        lowered = text.lower()
        modules = set(briefing["modules"])
        if any(word in lowered for word in ("rendez-vous", "rdv", "appointment", "calendar")):
            appointments = self._today_appointments(actor) if "crm" in modules else []
            return {
                "intent": "today_appointments",
                "invented": False,
                "answer": (
                    f"{len(appointments)} rendez-vous aujourd'hui."
                    if appointments
                    else "Aucun rendez-vous confirmé aujourd'hui dans le CRM."
                ),
                "data": appointments,
                "requires_confirmation": False,
            }
        if any(word in lowered for word in ("tâche", "tache", "task", "priorit")):
            overdue = briefing["overdue_tasks"]
            today = briefing["today_tasks"]
            return {
                "intent": "priority_tasks",
                "invented": False,
                "answer": (
                    f"{len(overdue)} tâche(s) en retard, {len(today)} échéance(s) aujourd'hui."
                    if overdue or today
                    else "Aucune tâche prioritaire n'est enregistrée pour vous."
                ),
                "data": {"overdue": overdue, "today": today, "open": briefing["open_tasks"]},
                "requires_confirmation": False,
            }
        if any(word in lowered for word in ("vente", "sales", "chiffre")):
            if "accounting" not in modules and "retail" not in modules:
                return {
                    "intent": "weekly_sales",
                    "invented": False,
                    "answer": "Les modules Retail ou Comptabilité ne sont pas activés pour cette entreprise.",
                    "data": [],
                    "requires_confirmation": False,
                }
            sales = self._week_sales(actor)
            return {
                "intent": "weekly_sales",
                "invented": False,
                "answer": (
                    f"Ventes confirmées cette semaine : {sales['total']} {sales['currency']}."
                    if sales["count"]
                    else "Aucune vente confirmée n'est enregistrée pour cette semaine."
                ),
                "data": sales,
                "requires_confirmation": False,
            }
        if any(word in lowered for word in ("rapport", "report", "gestionnaire", "manager")):
            return {
                "intent": "manager_report",
                "invented": False,
                "answer": "Rapport compilé à partir des tâches, responsabilités et modules réellement actifs.",
                "data": briefing,
                "requires_confirmation": False,
            }
        return {
            "intent": "unknown",
            "invented": False,
            "answer": "Je ne peux répondre qu'avec les rendez-vous, tâches, ventes confirmées ou un rapport de briefing. Aucune donnée n'a été inventée.",
            "data": {"permissions": briefing["permissions"], "modules": briefing["modules"]},
            "requires_confirmation": False,
        }

    @staticmethod
    def _module_visible(actor: User, code: str) -> bool:
        held = set(effective_permissions(actor))
        if code == "crm":
            return bool({"crm:appointments:read", "crm:clients:read"} & held)
        if code == "accounting":
            return "accounting:read" in held
        if code == "marketing":
            return "marketing:read" in held
        if code == "retail":
            return "retail:read" in held
        if code == "voice":
            return "modules:manage" in held
        return "modules:manage" in held or "ai:use" in held

    def _today_appointments(self, actor: User) -> list[dict]:
        from backend.app.models.crm import CRMAppointment

        now = datetime.now(timezone.utc)
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        rows = list(
            self._session.scalars(
                select(CRMAppointment).where(
                    CRMAppointment.company_id == actor.company_id,
                    CRMAppointment.is_deleted.is_(False),
                    CRMAppointment.start_time >= start,
                    CRMAppointment.start_time < end,
                )
            )
        )
        return [
            {
                "id": str(row.id),
                "title": row.title,
                "start_time": row.start_time.isoformat() if row.start_time else None,
                "status": row.status,
            }
            for row in rows
        ]

    def _week_sales(self, actor: User) -> dict:
        from backend.app.models.accounting import AccountingTransaction

        now = datetime.now(timezone.utc)
        start = now - timedelta(days=7)
        rows = list(
            self._session.scalars(
                select(AccountingTransaction).where(
                    AccountingTransaction.company_id == actor.company_id,
                    AccountingTransaction.transaction_type == "revenue",
                    AccountingTransaction.is_confirmed.is_(True),
                    AccountingTransaction.transaction_date >= start,
                )
            )
        )
        total = round(sum(row.amount for row in rows), 2)
        currency = rows[0].currency if rows else (actor.company.currency_code if actor.company else "CAD")
        return {"count": len(rows), "total": total, "currency": currency or "CAD"}

    def _team_card(self, user: User, responsibilities: list[EmployeeResponsibility]) -> dict:
        return {
            "id": str(user.id),
            "first_name": user.first_name,
            "last_name": user.last_name,
            "email": user.email,
            "role": user.role.value,
            "job_title": user.job_title,
            "department": user.department,
            "is_active": user.is_active,
            "responsibilities": [row.title for row in responsibilities],
            "reports_to_user_id": self._reports_to(user),
        }

    def _company_memberships(self, company_id: UUID) -> dict[UUID, CompanyMembership]:
        rows = self._session.scalars(
            select(CompanyMembership).where(CompanyMembership.company_id == company_id)
        )
        return {row.user_id: row for row in rows}

    def _report_ids(self, actor: User) -> set[UUID]:
        memberships = self._company_memberships(actor.company_id)
        children: dict[UUID, list[UUID]] = {}
        for user_id, membership in memberships.items():
            if membership.reports_to_user_id is not None:
                children.setdefault(membership.reports_to_user_id, []).append(user_id)
        found: set[UUID] = set()
        stack = list(children.get(actor.id, []))
        while stack:
            user_id = stack.pop()
            if user_id in found:
                continue
            found.add(user_id)
            stack.extend(children.get(user_id, []))
        return found

    def _visible_user_ids(self, actor: User) -> set[UUID]:
        if "users:manage" in effective_permissions(actor):
            return {
                user_id
                for user_id in self._session.scalars(select(User.id).where(User.company_id == actor.company_id))
            }
        visible = {actor.id, *self._report_ids(actor)}
        membership = self._company_memberships(actor.company_id).get(actor.id)
        if membership is not None and membership.reports_to_user_id is not None:
            visible.add(membership.reports_to_user_id)
        return visible

    def _task_scope_user_ids(self, actor: User) -> set[UUID]:
        if "users:manage" in effective_permissions(actor):
            return {
                user_id
                for user_id in self._session.scalars(select(User.id).where(User.company_id == actor.company_id))
            }
        return {actor.id, *self._report_ids(actor)}

    def _reports_to(self, user: User) -> str | None:
        membership = self._session.scalar(select(CompanyMembership).where(
            CompanyMembership.user_id == user.id,
            CompanyMembership.company_id == user.company_id,
        ))
        if membership is None or membership.reports_to_user_id is None:
            return None
        return str(membership.reports_to_user_id)

    @staticmethod
    def _task_payload(task: EmployeeTask) -> dict:
        return {
            "id": str(task.id),
            "title": task.title,
            "description": task.description,
            "priority": task.priority,
            "status": task.status,
            "due_at": task.due_at.isoformat() if task.due_at else None,
            "assignee_user_id": str(task.assignee_user_id),
        }
