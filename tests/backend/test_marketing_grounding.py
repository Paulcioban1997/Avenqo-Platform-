"""No provider calls: authoritative tenant aggregates and fail-closed credits."""
from types import SimpleNamespace
from uuid import UUID
from backend.app.ai.llm.schemas import LLMGeneration
from backend.app.ai.usage.exceptions import AIQuotaExceededError
from tests.backend.test_auth import auth_environment
from tests.backend.test_workspace_os import _ready
from tests.backend.test_security_center import headers


def test_marketing_context_uses_server_tenant_and_selected_dates(auth_environment, monkeypatch):
    client, factory, notifier = auth_environment
    owner = _ready(client, factory, notifier, "marketing-fixture@example.ca", "Marketing fixture", modules=("marketing",))
    expected = UUID(owner["company"]["id"])
    observed = {}
    class Analytics:
        def build(self, tenant, **kwargs):
            assert tenant.company_id == expected
            observed["dates"] = (str(kwargs["date_from"]), str(kwargs["date_to"]))
            return {"available": True, "summary": {"total_customers": 17}, "segments": [], "currency": "CAD",
                    "source_context": {"name": "Isolated fixture"}, "items": [{"email": "never-send@example.test"}]}
    class LLM:
        async def generate(self, **kwargs):
            observed["context"] = kwargs["system_instruction"]
            return LLMGeneration(content="Réponse de test", provider="fixture", model="fixture")
    monkeypatch.setattr("backend.app.services.media_generation_service.resolve_media_analytics", lambda db: Analytics())
    monkeypatch.setattr("backend.app.services.media_generation_service.resolve_media_llm", lambda: LLM())
    response = client.post("/api/v1/media/generations?module=marketing", headers=headers(owner), json={
        "prompt": "Analyse les clients de notre entreprise", "period": "custom", "date_from": "2017-01-01", "date_to": "2017-12-31",
        "company_id": "foreign-tenant-ignored", "summary": {"total_customers": 999999}})
    assert response.status_code == 201, response.json()
    assert observed["dates"] == ("2017-01-01", "2017-12-31")
    assert '"total_customers": 17' in observed["context"]
    assert "999999" not in observed["context"] and "never-send" not in observed["context"]


def test_marketing_quota_failure_never_calls_provider(auth_environment, monkeypatch):
    client, factory, notifier = auth_environment
    owner = _ready(client, factory, notifier, "marketing-quota@example.ca", "Quota fixture", modules=("marketing",))
    calls = []
    class LLM:
        async def generate(self, **kwargs):
            calls.append(kwargs)
            raise AssertionError("Provider must not be called")
    monkeypatch.setattr("backend.app.services.media_generation_service.resolve_media_llm", lambda: LLM())
    def refuse(*args, **kwargs):
        raise AIQuotaExceededError("INSUFFICIENT_AI_CREDITS")
    monkeypatch.setattr("backend.app.ai.usage.service.AIUsageService.reserve_credits", refuse)
    response = client.post("/api/v1/media/generations?module=marketing", headers=headers(owner), json={"prompt": "Analyse nos données disponibles"})
    assert response.status_code == 402, response.json()
    assert calls == []


def test_media_and_marketing_are_separated_and_revocation_applies(auth_environment, monkeypatch):
    from backend.app.models import MediaGeneration, User
    from backend.app.core.permission_grants import encode_grants
    from backend.app.models.base import UserRole

    client, factory, notifier = auth_environment
    marketing = _ready(client, factory, notifier, "marketing-only@example.ca", "Marketing only", modules=("marketing",))
    media = _ready(client, factory, notifier, "media-only@example.ca", "Media only", modules=("media",))
    both = _ready(client, factory, notifier, "both-drafts@example.ca", "Both drafts", modules=("marketing", "media"))
    neither = _ready(client, factory, notifier, "no-drafts@example.ca", "No drafts")
    calls = []
    analytics = []

    class Analytics:
        def build(self, tenant, **kwargs):
            analytics.append(tenant.company_id)
            return {"available": True, "summary": {"customers": 42}, "segments": []}

    class LLM:
        async def generate(self, **kwargs):
            calls.append(kwargs)
            return LLMGeneration(content="Draft fixture", provider="fixture", model="fixture")

    monkeypatch.setattr("backend.app.services.media_generation_service.resolve_media_llm", lambda: LLM())
    monkeypatch.setattr("backend.app.services.media_generation_service.resolve_media_analytics", lambda db: Analytics())

    def post(account, module):
        return client.post(f"/api/v1/media/generations?module={module}", headers=headers(account),
                           json={"prompt": "Prepare a professional draft", "kind": "marketing_text"})

    def history(account, module):
        return client.get(f"/api/v1/media/generations?module={module}", headers=headers(account))

    assert post(marketing, "media").status_code == 403
    assert post(media, "marketing").status_code == 403
    assert post(neither, "marketing").status_code == 403
    assert post(neither, "media").status_code == 403
    assert calls == []
    assert client.get("/api/v1/media/generations", headers=headers(both)).status_code == 422

    assert post(marketing, "marketing").status_code == 201
    assert post(media, "media").status_code == 201
    assert "customers" not in calls[-1]["system_instruction"]
    assert analytics == [UUID(marketing["company"]["id"])]
    assert post(both, "marketing").status_code == 201
    assert post(both, "media").status_code == 201
    assert len(history(both, "marketing").json()) == 1
    assert len(history(both, "media").json()) == 1
    assert history(media, "marketing").status_code == 403
    assert history(marketing, "media").status_code == 403

    with factory() as db:
        user = db.get(User, UUID(both["user"]["id"]))
        assert user is not None
        # Historical unlabelled rows are retained, not attributed by guesswork.
        db.add(MediaGeneration(company_id=user.company_id, created_by_user_id=user.id,
                               kind="marketing_text", prompt="Legacy", output_text="Private legacy"))
        colleague = User(company_id=user.company_id, email="colleague@example.test",
                         first_name="QA", last_name="Colleague", password_hash=user.password_hash)
        db.add(colleague)
        db.flush()
        db.add(MediaGeneration(company_id=user.company_id, created_by_user_id=colleague.id,
                               kind="marketing:marketing_text", prompt="Private colleague", output_text="Private draft"))
        user.role = UserRole.USER
        user.permission_grants = encode_grants(("ai:use", "data:read"))
        db.commit()

    assert post(both, "marketing").status_code == 403
    assert post(both, "media").status_code == 403
    assert history(both, "marketing").status_code == 403
    with factory() as db:
        user = db.get(User, UUID(both["user"]["id"]))
        user.permission_grants = encode_grants(("marketing:read", "ai:use", "data:read"))
        db.commit()
    # A scoped employee drafts only from the prompt, not whole-company aggregates.
    before = len(analytics)
    assert post(both, "marketing").status_code == 201
    assert len(analytics) == before
    assert post(both, "media").status_code == 403
    assert len(history(both, "marketing").json()) == 1
    assert all(row["prompt"] not in {"Legacy", "Private colleague"} for row in history(both, "marketing").json())
    with factory() as db:
        user = db.get(User, UUID(both["user"]["id"]))
        user.permission_grants = encode_grants(())
        db.commit()
    assert post(both, "marketing").status_code == 403
    assert history(both, "marketing").status_code == 403
