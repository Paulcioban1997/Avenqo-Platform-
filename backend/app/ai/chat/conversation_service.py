from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.ai.chat.exceptions import ConversationNotFoundError
from backend.app.models import AIConversation, AIMessage, AIMessageRole, AIMessageSource
from backend.app.core.locale_catalog import resolve_locale
from backend.app.core.tenant_execution import peek_tenant_execution

if TYPE_CHECKING:
    from backend.app.ai.chat.source_service import RetrievedSource


class ConversationService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def _assert_bound_tenant(self, tenant_id: UUID) -> None:
        bound = peek_tenant_execution()
        if bound is not None and bound.company_id != tenant_id:
            raise ConversationNotFoundError("Conversation introuvable")

    def create(self, tenant_id: UUID, user_id: UUID, title: str, locale: str = "fr") -> AIConversation:
        self._assert_bound_tenant(tenant_id)
        item = AIConversation(company_id=tenant_id, user_id=user_id, title=title, locale=resolve_locale(locale))
        self._db.add(item); self._db.commit(); self._db.refresh(item)
        return item

    def list(self, tenant_id: UUID, user_id: UUID) -> list[AIConversation]:
        self._assert_bound_tenant(tenant_id)
        return list(self._db.scalars(select(AIConversation).where(AIConversation.company_id == tenant_id, AIConversation.user_id == user_id).order_by(AIConversation.updated_at.desc())).all())

    def get(self, tenant_id: UUID, user_id: UUID, conversation_id: UUID) -> AIConversation:
        self._assert_bound_tenant(tenant_id)
        item = self._db.scalar(select(AIConversation).where(AIConversation.id == conversation_id, AIConversation.company_id == tenant_id, AIConversation.user_id == user_id))
        if item is None:
            raise ConversationNotFoundError("Conversation introuvable")
        return item

    def ensure_locale(
        self,
        tenant_id: UUID,
        user_id: UUID,
        conversation_id: UUID,
        requested_locale: str,
        *,
        explicit: bool = False,
    ) -> str:
        item = self.get(tenant_id, user_id, conversation_id)
        canonical = resolve_locale(requested_locale)
        if explicit or not item.locale:
            if item.locale != canonical:
                item.locale = canonical
                self._db.commit()
        return item.locale or canonical

    def messages(self, tenant_id: UUID, conversation_id: UUID, limit: int = 12) -> list[AIMessage]:
        self._assert_bound_tenant(tenant_id)
        return list(self._db.scalars(select(AIMessage).where(AIMessage.conversation_id == conversation_id, AIMessage.company_id == tenant_id).order_by(AIMessage.created_at.desc()).limit(limit)).all())[::-1]

    def add_message(self, tenant_id: UUID, conversation_id: UUID, role: AIMessageRole, content: str, provider: str | None = None, model: str | None = None, token_usage: dict[str, object] | None = None) -> AIMessage:
        self._assert_bound_tenant(tenant_id)
        item = AIMessage(conversation_id=conversation_id, company_id=tenant_id, role=role, content=content, provider=provider, model=model, token_usage=token_usage)
        self._db.add(item); self._db.commit(); self._db.refresh(item)
        return item

    def add_sources(self, tenant_id: UUID, message_id: UUID, sources: list[RetrievedSource]) -> None:
        self._assert_bound_tenant(tenant_id)
        for source in sources:
            self._db.add(AIMessageSource(message_id=message_id, company_id=tenant_id, source_type=source.source_type, source_identifier=source.identifier, source_metadata={"name": source.name, **source.metadata}))
        self._db.commit()

    def delete(self, tenant_id: UUID, user_id: UUID, conversation_id: UUID) -> None:
        self._assert_bound_tenant(tenant_id)
        self._db.delete(self.get(tenant_id, user_id, conversation_id)); self._db.commit()