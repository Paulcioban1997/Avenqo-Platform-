from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from backend.app.services.finance_cpa_policy import AccountantMandate, mandate_permissions, validate_mandate_terms

NOW = datetime(2027, 1, 2, tzinfo=timezone.utc)


def fixture():
    m = AccountantMandate(uuid4(), uuid4(), uuid4(), NOW, NOW+timedelta(days=30), NOW, None,
                          frozenset({"accounting:read", "tax:read"}))
    ctx = dict(actor_id=m.user_id, company_id=m.company_id, now=NOW, membership_active=True,
               user_active=True, is_platform_operator=False)
    return m, ctx


def test_active_accepted_read_only_mandate():
    m, ctx = fixture()
    assert mandate_permissions(m, **ctx) == {"accounting:read", "tax:read"}


@pytest.mark.parametrize("field,value", [("actor_id", uuid4()), ("company_id", uuid4()),
    ("membership_active", False), ("user_active", False), ("is_platform_operator", True),
    ("now", NOW+timedelta(days=30)), ("now", NOW-timedelta(seconds=1)), ("now", NOW.replace(tzinfo=None))])
def test_context_denials(field, value):
    m, ctx = fixture()
    assert not mandate_permissions(m, **(ctx | {field: value}))


@pytest.mark.parametrize("overrides", [dict(accepted_at=None), dict(revoked_at=NOW),
    dict(expires_at=NOW+timedelta(days=366)), dict(starts_at=NOW.replace(tzinfo=None)),
    dict(accepted_at=NOW+timedelta(days=30)), dict(permissions=frozenset({"accounting:read", "accounting:write"})),
    dict(permissions=frozenset({"accounting:read", "billing:manage"})), dict(permissions=frozenset({"tax:read"}))])
def test_mandate_denials(overrides):
    m, ctx = fixture()
    assert not mandate_permissions(replace(m, **overrides), **ctx)


def test_owner_cannot_self_grant():
    m, ctx = fixture()
    with pytest.raises(ValueError, match="self_grant"):
        validate_mandate_terms(replace(m, owner_id=m.user_id))
