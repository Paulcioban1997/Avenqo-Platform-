"""TOTP RFC 6238 sans dépendance externe."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time


def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _normalize_secret(secret: str) -> bytes:
    padded = secret.strip().upper()
    padded += "=" * ((8 - len(padded) % 8) % 8)
    return base64.b32decode(padded, casefold=True)


def totp_code(secret: str, *, for_time: int | None = None, step: int = 30, digits: int = 6) -> str:
    counter = int((for_time if for_time is not None else time.time()) // step)
    digest = hmac.new(_normalize_secret(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{number % (10 ** digits):0{digits}d}"


def matching_totp_counter(secret: str, code: str, *, window: int = 1, now: int | None = None) -> int | None:
    candidate = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(candidate) != 6:
        return None
    current = int(now if now is not None else time.time())
    for drift in range(-window, window + 1):
        moment = current + drift * 30
        if hmac.compare_digest(totp_code(secret, for_time=moment), candidate):
            return moment // 30
    return None


def verify_totp(secret: str, code: str, *, window: int = 1) -> bool:
    return matching_totp_counter(secret, code, window=window) is not None


def provisioning_uri(secret: str, email: str, issuer: str = "Avenqo") -> str:
    return (
        f"otpauth://totp/{issuer}:{email}?secret={secret}&issuer={issuer}&algorithm=SHA1&digits=6&period=30"
    )


def _mfa_fernet():
    import base64
    import hashlib

    from cryptography.fernet import Fernet, MultiFernet

    from backend.app.config.settings import get_settings

    settings = get_settings()
    keys = settings.mfa_encryption_keys
    if keys:
        return MultiFernet([Fernet(key.encode("ascii")) for key in keys])
    # Preserve existing MFA while an explicit, separate key ring is prepared.
    material = hashlib.sha256(settings.auth_jwt_secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(material))


def encrypt_mfa_secret(secret: str) -> str:
    return _mfa_fernet().encrypt(secret.encode("ascii")).decode("ascii")


def decrypt_mfa_secret(token: str) -> str:
    return _mfa_fernet().decrypt(token.encode("ascii")).decode("ascii")


def rotate_mfa_secret(token: str) -> str:
    from cryptography.fernet import MultiFernet

    cipher = _mfa_fernet()
    if not isinstance(cipher, MultiFernet):
        raise ValueError("Explicit MFA encryption key ring required for rotation")
    original = cipher.decrypt(token.encode("ascii"))
    rotated = cipher.rotate(token.encode("ascii"))
    if cipher.decrypt(rotated) != original:
        raise ValueError("MFA rotation verification failed")
    return rotated.decode("ascii")


def generate_recovery_codes(count: int = 8) -> list[str]:
    return [secrets.token_hex(4).upper() + "-" + secrets.token_hex(4).upper() for _ in range(count)]


def hash_recovery_code(code: str) -> str:
    from backend.app.core.security import hash_token

    return hash_token(_normalize_recovery_code(code))


def _normalize_recovery_code(code: str) -> str:
    return "".join(ch for ch in (code or "") if ch.isalnum()).upper()


def consume_recovery_code(stored_hashes: str | None, code: str) -> tuple[bool, str | None]:
    import json

    if not stored_hashes:
        return False, stored_hashes
    try:
        hashes = json.loads(stored_hashes)
    except json.JSONDecodeError:
        return False, stored_hashes
    if not isinstance(hashes, list):
        return False, stored_hashes
    candidate = hash_recovery_code(code)
    remaining: list[str] = []
    matched = False
    for item in hashes:
        if not matched and hmac.compare_digest(str(item), candidate):
            matched = True
            continue
        remaining.append(str(item))
    return matched, json.dumps(remaining) if matched else stored_hashes
