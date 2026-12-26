"""Minimal RFC 6238 TOTP implementation using Python stdlib (no extra dependencies)."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote


def generate_totp_secret() -> str:
    """Generate a 160-bit Base32-encoded TOTP secret."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _hotp(secret: str, counter: int, digits: int = 6) -> str:
    padded = secret.upper() + "=" * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10**digits)
    return str(code_int).zfill(digits)


def generate_totp_code(secret: str, *, timestamp: float | None = None, step: int = 30) -> str:
    ts = int(timestamp if timestamp is not None else time.time())
    return _hotp(secret, ts // step)


def verify_totp_code(
    secret: str,
    code: str,
    *,
    window: int = 1,
    step: int = 30,
    timestamp: float | None = None,
) -> bool:
    """Constant-time verification allowing ±window time-step drift."""
    cleaned = code.strip().replace(" ", "")
    if not cleaned.isdigit() or len(cleaned) != 6 or not secret:
        return False
    ts = int(timestamp if timestamp is not None else time.time())
    current_counter = ts // step
    matched = False
    for delta in range(-window, window + 1):
        candidate = _hotp(secret, current_counter + delta)
        if hmac.compare_digest(candidate, cleaned):
            matched = True
    return matched


def build_otpauth_uri(*, secret: str, email: str, issuer: str = "StoneCrusher ERP") -> str:
    label = quote(f"{issuer}:{email}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&digits=6&period=30"


def generate_recovery_codes(count: int = 8) -> list[str]:
    """Generate human-typable single-use recovery codes (e.g. ABCD-EF12)."""
    codes: list[str] = []
    for _ in range(count):
        raw = secrets.token_hex(4).upper()
        codes.append(f"{raw[:4]}-{raw[4:]}")
    return codes
