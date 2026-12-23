from __future__ import annotations
import base64
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass

_ROUNDS = 240000
_ALGORITHM = "pbkdf2_sha256"
COOKIE_NAME = "lydarr_session"
_VIA_NETWORK = "network"
_VIA_PASSWORD = "password"


@dataclass(frozen=True)
class Session:
    username: str
    network: bool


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
        expected = _decode(digest)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, expected)


def issue_session(
    username: str, secret: str, *, hours: int, network: bool = False
) -> str:
    expires = int(time.time()) + hours * 3600
    via = _VIA_NETWORK if network else _VIA_PASSWORD
    payload = f"{via}|{username}|{expires}"
    return f"{_encode(payload.encode())}.{_sign(payload, secret)}"


def _signed_payload(token: str, secret: str) -> tuple[bool, str, int] | None:
    try:
        encoded, signature = token.split(".", 1)
        payload = _decode(encoded).decode()
    except (ValueError, TypeError, UnicodeDecodeError):
        return None
    if not constant_time_equals(signature, _sign(payload, secret)):
        return None
    try:
        via, rest = payload.split("|", 1)
        username, expires = rest.rsplit("|", 1)
        vence = int(expires)
    except ValueError:
        return None
    if via not in (_VIA_NETWORK, _VIA_PASSWORD):
        return None
    return (via == _VIA_NETWORK, username, vence)


def read_session(token: str, secret: str) -> Session | None:
    leida = _signed_payload(token, secret)
    if leida is None:
        return None
    network, username, expires = leida
    if expires < time.time():
        return None
    return Session(username=username, network=network)


def current_session(token: str | None, secret: str, auth_method: str) -> Session | None:
    sesion = read_session(token, secret) if token else None
    if sesion is not None and sesion.network and (auth_method == "always"):
        return None
    return sesion


def session_expiry(token: str, secret: str) -> int | None:
    leida = _signed_payload(token, secret)
    return None if leida is None else leida[2]


def _sign(payload: str, secret: str) -> str:
    digest = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
    return _encode(digest)


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


__all__ = [
    "COOKIE_NAME",
    "Session",
    "constant_time_equals",
    "current_session",
    "hash_password",
    "issue_session",
    "session_expiry",
    "read_session",
    "verify_password",
]
