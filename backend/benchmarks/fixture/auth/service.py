"""Authentication service for the bench app.

Provides password hashing, login verification, and refresh-token issuing.
"""

import hashlib
import hmac
import secrets
import time

from auth.models import User

_SALT_BYTES = 16
_TOKEN_TTL_SECONDS = 3600


def hash_password(password: str) -> str:
    salt = secrets.token_hex(_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt, expected = stored.split("$", 1)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000)
    return hmac.compare_digest(digest.hex(), expected)


class LoginError(Exception):
    pass


class LoginService:
    """Verifies credentials and issues opaque refresh tokens."""

    def __init__(self, users: dict[str, User]) -> None:
        self.users = users
        self.active_tokens: dict[str, str] = {}

    def login(self, email: str, password: str) -> str:
        user = self.users.get(email)
        if user is None or not verify_password(password, user.password_hash):
            raise LoginError("invalid credentials")
        token = secrets.token_urlsafe(32)
        self.active_tokens[token] = user.email
        return token

    def refresh_token(self, token: str) -> str:
        """Exchange a still-valid refresh token for a new one."""
        email = self.active_tokens.pop(token, None)
        if email is None:
            raise LoginError("token revoked or unknown")
        fresh = secrets.token_urlsafe(32)
        self.active_tokens[fresh] = email
        return fresh

    def validate_session(self, token: str) -> User:
        issued_at = time.time()
        email = self.active_tokens.get(token)
        if email is None:
            raise LoginError("no session")
        user = self.users[email]
        if issued_at - user.created_at > _TOKEN_TTL_SECONDS:
            raise LoginError("session expired")
        return user
