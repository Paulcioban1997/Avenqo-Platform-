"""Secret and private-tenant-data scrubbing. Used for logs, memory, diffs and audit."""
from __future__ import annotations

import fnmatch
import re
from pathlib import PurePosixPath

REDACTED = "[REDACTED]"

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("pem", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("openai_key", re.compile(r"\bsk-(?:proj-|live-|ant-)?[A-Za-z0-9_\-]{20,}\b")),
    ("stripe_key", re.compile(r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}\b|\bwhsec_[A-Za-z0-9]{16,}\b")),
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b")),
    ("google_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b")),
    ("db_url_password", re.compile(r"\b([a-z][a-z0-9+.\-]*://[^\s:/@]+:)([^\s@/]+)(@)", re.I)),
    ("bearer", re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/\-]{16,}=*")),
]

_ASSIGNMENT = re.compile(
    r"""(?ix)
    (\b[A-Za-z0-9_.\-]*(?:secret|token|passw(?:or)?d|api[_\-]?key|private[_\-]?key|credential|dsn)[A-Za-z0-9_.\-]*\s*["']?\s*[:=]\s*["']?)
    ([^\s"',;]{6,})
    """
)

_EMAIL = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_PHONE = re.compile(r"(?<![\w.])\+?\d(?:[\s().\-]{0,2}\d){9,13}(?![\w])")
_TENANT_ID = re.compile(r"(?i)\b((?:company|tenant|customer|org(?:anization)?)[_\-]?id\s*[:=]\s*[\"']?)([0-9a-f\-]{8,}|\d+)")

SECRET_PATH_GLOBS = (
    ".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*",
    "*.kdbx", "credentials*", "secrets*", "*.secret", "*.secrets", ".npmrc", ".pypirc",
    ".netrc", "service-account*.json", "*.tfstate", "*.tfvars",
)
_ALLOWED_TEMPLATES = (".env.example", ".env.sample", ".env.template")


def scrub_secrets(text: str) -> str:
    """Replace anything that looks like a credential. Idempotent."""
    if not text:
        return text
    out = text
    for name, pat in _PATTERNS:
        if name == "db_url_password":
            out = pat.sub(lambda m: f"{m.group(1)}{REDACTED}{m.group(3)}", out)
        elif name == "bearer":
            out = pat.sub(lambda m: f"{m.group(1)}{REDACTED}", out)
        else:
            out = pat.sub(REDACTED, out)
    out = _ASSIGNMENT.sub(lambda m: f"{m.group(1)}{REDACTED}", out)
    return out


def contains_secret(text: str) -> bool:
    return scrub_secrets(text) != text


def scrub_tenant_data(text: str) -> str:
    """Remove emails, phone numbers and tenant/company identifiers (private tenant data)."""
    if not text:
        return text
    out = _TENANT_ID.sub(lambda m: f"{m.group(1)}[TENANT]", text)
    out = _EMAIL.sub("[EMAIL]", out)
    out = _PHONE.sub("[PHONE]", out)
    return out


def scrub_all(text: str) -> str:
    return scrub_tenant_data(scrub_secrets(text))


def is_secret_path(path: str) -> bool:
    """True for files that must never be read into a context, memory or prompt."""
    p = PurePosixPath(path.replace("\\", "/"))
    name = p.name
    if name in _ALLOWED_TEMPLATES:
        return False
    for glob in SECRET_PATH_GLOBS:
        if fnmatch.fnmatch(name.lower(), glob.lower()):
            return True
    return any(part in (".ssh", ".aws", ".gnupg") for part in p.parts)
