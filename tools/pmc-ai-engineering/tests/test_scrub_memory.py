import pytest

from pmc_ai.memory import Memory, MemoryRejected
from pmc_ai.scrub import contains_secret, is_secret_path, scrub_all, scrub_secrets


FAKE = {
    "github": "ghp_" + "a" * 36,
    "openai": "sk-" + "b" * 40,
    "stripe": "sk_live_" + "c" * 24,
    "aws": "AKIA" + "D" * 16,
    "jwt": ".".join(["eyJ" + "h" * 17, "eyJ" + "s" * 25, "z" * 16]),
}


@pytest.mark.parametrize("name", list(FAKE))
def test_known_token_shapes_are_redacted(name):
    out = scrub_secrets(f"value is {FAKE[name]} ok")
    assert FAKE[name] not in out and "[REDACTED]" in out


def test_db_url_password_and_assignments():
    pw = "hunter" + "2xyz"
    url = "postgresql://" + "user:" + pw + "@db.host:5432/x"
    out = scrub_secrets("DATABASE_URL=" + url + " and api_key = " + "abcdef" + "123456")
    assert pw not in out and "abcdef123456" not in out


def test_pem_block_removed():
    pem = "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBg\n-----END PRIVATE KEY-----"
    assert "MIIEvQ" not in scrub_secrets("x\n" + pem + "\ny")


def test_scrub_is_idempotent_and_clean_text_untouched():
    t = "def add(a, b):\n    return a + b  # nothing secret here"
    assert scrub_secrets(t) == t and not contains_secret(t)
    s = scrub_secrets("token=" + "x" * 30)
    assert scrub_secrets(s) == s


def test_tenant_data_removed():
    out = scrub_all("contact jean.tremblay@client.ca +1 (514) 555-0199 company_id=3f2b8c1e-aaaa-bbbb-cccc-123456789abc")
    assert "@client.ca" not in out and "555-0199" not in out and "3f2b8c1e" not in out


@pytest.mark.parametrize("p,exp", [(".env", True), (".env.production", True), (".env.example", False), ("keys/server.pem", True),
                                   ("a/id_rsa", True), ("src/app.py", False), ("credentials.json", True), (".aws/config", True)])
def test_secret_paths(p, exp):
    assert is_secret_path(p) is exp


def test_memory_never_stores_secrets_or_tenant_data(tmp_path):
    mem = Memory(tmp_path / "m.jsonl")
    e = mem.add("lesson", f"Use the retry wrapper. key {FAKE['openai']} jean@client.ca company_id=12345678", tags=["x"])
    raw = (tmp_path / "m.jsonl").read_text()
    assert FAKE["openai"] not in raw and "client.ca" not in raw and "12345678" not in raw
    assert mem.add("lesson", e["text"])["id"] == e["id"]  # dedup
    assert mem.count() == 1


def test_memory_rejects_bad_kind_and_pure_secret(tmp_path):
    mem = Memory(tmp_path / "m.jsonl")
    with pytest.raises(MemoryRejected):
        mem.add("secret_dump", "hello")
    with pytest.raises(MemoryRejected):
        mem.add("lesson", FAKE["github"])
    with pytest.raises(MemoryRejected):
        mem.add("lesson", "x" * 5000)


def test_memory_search_and_bom_tolerance(tmp_path):
    mem = Memory(tmp_path / "m.jsonl")
    mem.add("error_pattern", "Alembic upgrade fails when revision 0078 is missing; restore the file")
    mem.add("lesson", "Voice IVR greeting must be tenant branded")
    hits = mem.search("alembic revision")
    assert hits and "Alembic" in hits[0]["text"]
    p = tmp_path / "m.jsonl"
    p.write_bytes(b"\xef\xbb\xbf" + p.read_bytes())
    assert Memory(p).count() == 2
