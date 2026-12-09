"""Token and signing helpers.

- Opaque tokens (sessions, invitations) are random, sent to the client once, and stored only
  as a SHA-256 hash, so a database leak does not leak usable tokens.
- Short-lived signed values (OAuth state) use HMAC-SHA256 with an expiry.
"""

import base64
import hashlib
import hmac
import secrets
import time


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def sign(value: str, secret: str, *, now: float | None = None) -> str:
    issued = str(int(now if now is not None else time.time()))
    payload = f"{_b64(value.encode())}.{issued}"
    signature = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
    return f"{payload}.{_b64(signature)}"


def unsign(signed: str, secret: str, *, max_age_s: int, now: float | None = None) -> str | None:
    """Return the original value, or None if the signature is invalid or expired."""
    try:
        encoded, issued, signature = signed.split(".")
        expected = hmac.new(
            secret.encode(), f"{encoded}.{issued}".encode(), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(expected, _unb64(signature)):
            return None
        current = now if now is not None else time.time()
        if current - int(issued) > max_age_s or int(issued) > current + 60:
            return None
        return _unb64(encoded).decode()
    except (ValueError, UnicodeDecodeError):
        return None
