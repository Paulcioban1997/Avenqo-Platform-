import pytest

from scripts.verify_unified_release import TARGETS, check, read_json

SHA = "a" * 40


def fake(endpoint, *, environment="sandbox"):
    if endpoint.endswith("/ready"):
        return {"git_sha": SHA, "status": "ready", "database": "ok",
                "artifact_storage": "ok", "migrations": "ok"}
    return {"git_sha": SHA, "status": "healthy", "environment": environment}


@pytest.mark.parametrize("environment", ["sandbox", "production"])
def test_matching_release_identity(environment):
    calls = []
    def fetch(url):
        calls.append(url)
        return fake(url, environment=environment)
    result = check(environment, SHA, fetch)
    assert result["identity_gate"] == "PASS"
    assert calls == list(TARGETS[environment])
    assert "commercial functionality" in result["not_certified"]


@pytest.mark.parametrize(("field", "value"), [
    ("git_sha", "b" * 40), ("git_sha", "unknown"),
    ("environment", "production"), ("status", "degraded"),
])
def test_mismatched_frontend_blocks(field, value):
    def fetch(url):
        data = fake(url)
        if url == TARGETS["sandbox"][2]:
            data[field] = value
        return data
    assert check("sandbox", SHA, fetch)["identity_gate"] == "NO-GO"


@pytest.mark.parametrize("migration", ["pending", "unverified", None])
def test_migrations_must_be_verified(migration):
    def fetch(url):
        data = fake(url)
        if url.endswith("/ready"):
            data["migrations"] = migration
        return data
    assert check("sandbox", SHA, fetch)["identity_gate"] == "NO-GO"


def test_error_does_not_leak_response_or_exception():
    def fetch(_):
        raise OSError("sensitive-marker")
    result = check("sandbox", SHA, fetch)
    assert result["identity_gate"] == "NO-GO"
    assert "sensitive-marker" not in repr(result)
    assert all(item["status"] == "BLOCKED" for item in result["services"])


def test_rejects_short_sha_and_unapproved_endpoint():
    with pytest.raises(ValueError):
        check("sandbox", "abc123", fake)
    with pytest.raises(ValueError):
        read_json("https://example.invalid/health")
