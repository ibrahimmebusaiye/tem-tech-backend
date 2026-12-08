import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.fernet import Fernet

from app.core.config import settings


def _fernet() -> Fernet:
    configured = settings.MFA_ENCRYPTION_KEY.get_secret_value() if settings.MFA_ENCRYPTION_KEY else settings.JWT_SECRET_KEY.get_secret_value()
    key = base64.urlsafe_b64encode(hashlib.sha256(configured.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_mfa_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt_mfa_secret(encrypted: str) -> str:
    return _fernet().decrypt(encrypted.encode("ascii")).decode("utf-8")


def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def build_otpauth_uri(secret: str, email: str) -> str:
    issuer = "TEM-TECH Communication"
    label = quote(f"{issuer}:{email}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"


def _totp(secret: str, timestamp: int) -> str:
    normalized = secret.upper()
    normalized += "=" * ((8 - len(normalized) % 8) % 8)
    key = base64.b32decode(normalized, casefold=True)
    counter = int(timestamp // 30)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{binary % 1_000_000:06d}"


def matching_totp_step(secret: str, code: str, timestamp: int | None = None) -> int | None:
    if not code or len(code) != 6 or not code.isdigit():
        return None
    current = int(time.time()) if timestamp is None else timestamp
    current_step = current // 30
    for offset in (-1, 0, 1):
        step = current_step + offset
        if step >= 0 and hmac.compare_digest(_totp(secret, step * 30), code):
            return step
    return None


def verify_totp(secret: str, code: str, timestamp: int | None = None) -> bool:
    return matching_totp_step(secret, code, timestamp) is not None


def generate_recovery_codes(count: int = 8) -> tuple[list[str], list[str]]:
    plain = []
    for _ in range(count):
        token = secrets.token_hex(10).upper()
        plain.append("-".join(token[index:index + 5] for index in range(0, 20, 5)))
    hashed = [hashlib.sha256(code.encode("ascii")).hexdigest() for code in plain]
    return plain, hashed


def verify_recovery_code(user, code: str) -> bool:
    normalized = code.strip().upper()
    digest = hashlib.sha256(normalized.encode("ascii", errors="ignore")).hexdigest()
    stored = list(user.mfa_recovery_codes or [])
    match_index = next((index for index, item in enumerate(stored) if hmac.compare_digest(item, digest)), None)
    if match_index is None:
        return False
    stored.pop(match_index)
    user.mfa_recovery_codes = stored
    return True


def verify_mfa_code(user, code: str) -> bool:
    if not user.mfa_secret_encrypted:
        return False
    secret = decrypt_mfa_secret(user.mfa_secret_encrypted)
    matched_step = matching_totp_step(secret, code)
    if matched_step is not None:
        if user.mfa_last_used_step is not None and matched_step <= user.mfa_last_used_step:
            return False
        user.mfa_last_used_step = matched_step
        return True
    return verify_recovery_code(user, code)
