from __future__ import annotations
import base64
import hashlib
import hmac
import secrets
import time

_ROUNDS = 240000
_ALGORITHM = "pbkdf2_sha256"
COOKIE_NAME = "lydarr_session"


def constant_time_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(
        left.encode("utf-8", "surrogatepass"), right.encode("utf-8", "surrogatepass")
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ROUNDS)
    return f"{_ALGORITHM}${_ROUNDS}${_encode(salt)}${_encode(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, rounds, salt, digest = stored.split("$")
        if algorithm != _ALGORITHM:
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), _decode(salt), int(rounds)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, _decode(digest))


def issue_session(username: str, secret: str, *, hours: int) -> str:
    expires = int(time.time()) + hours * 3600
    payload = f"{username}|{expires}"
    return f"{_encode(payload.encode())}.{_sign(payload, secret)}"


def read_session(token: str, secret: str) -> str | None:
    try:
        encoded, signature = token.split(".", 1)
        payload = _decode(encoded).decode()
        username, expires = payload.rsplit("|", 1)
    except (ValueError, TypeError, UnicodeDecodeError):
        return None
    if not constant_time_equals(signature, _sign(payload, secret)):
        return None
    if int(expires) < time.time():
        return None
    return username


def session_expiry(token: str, secret: str) -> int | None:
    try:
        encoded, signature = token.split(".", 1)
        payload = _decode(encoded).decode()
        _, expires = payload.rsplit("|", 1)
    except (ValueError, TypeError, UnicodeDecodeError):
        return None
    if not constant_time_equals(signature, _sign(payload, secret)):
        return None
    try:
        return int(expires)
    except ValueError:
        return None


def _sign(payload: str, secret: str) -> str:
    digest = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
    return _encode(digest)


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


__all__ = [
    "COOKIE_NAME",
    "constant_time_equals",
    "hash_password",
    "issue_session",
    "session_expiry",
    "read_session",
    "verify_password",
]
