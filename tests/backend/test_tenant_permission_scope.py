import pytest

from backend.app.core.tenant_permission_scope import TenantPermissionScopeRequired, target_permission_grants


@pytest.mark.parametrize('source,initialized,target,expected', [
    (None, False, None, None),
    ('["users:manage"]', True, '["accounting:read"]', '["accounting:read"]'),
    ('["users:manage"]', True, '[]', '[]'),
    ('[]', True, None, None),
    (None, True, '["accounting:read"]', '["accounting:read"]'),
])
def test_only_target_grants_returned(source, initialized, target, expected):
    assert target_permission_grants(source, initialized=initialized, target_grants=target) == expected


@pytest.mark.parametrize('source,initialized,target', [
    ('["users:manage"]', False, None), ('[]', False, None), ('bad', False, None),
    (None, False, '["users:manage"]'), (None, True, 'bad'), (None, True, '{}'),
    (None, True, '[null]'), (None, True, '[1]'),
])
def test_unknown_or_corrupted_destination_is_not_role_fallback(source, initialized, target):
    with pytest.raises(TenantPermissionScopeRequired):
        target_permission_grants(source, initialized=initialized, target_grants=target)
