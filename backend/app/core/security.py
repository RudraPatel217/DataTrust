"""Cryptographic helpers: Argon2id password hashing and opaque token digests."""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

_password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
)


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against its stored Argon2id hash."""
    try:
        return _password_hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def needs_rehash(password_hash: str) -> bool:
    """Check if stored password hash parameters should be upgraded."""
    return _password_hasher.check_needs_rehash(password_hash)


def generate_token(nbytes: int = 32) -> str:
    """Generate a URL-safe cryptographically random token."""
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str, secret_key: str) -> str:
    """Derive a keyed SHA-256 HMAC digest for storing session/reset tokens safely."""
    return hmac.new(
        secret_key.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_token_digest(token: str, expected_digest: str, secret_key: str) -> bool:
    """Constant-time token digest verification."""
    candidate = hash_token(token, secret_key)
    return hmac.compare_digest(candidate, expected_digest)


def utc_now() -> datetime:
    """Return timezone-aware UTC now."""
    return datetime.now(UTC)


def expires_in_minutes(minutes: int) -> datetime:
    """Return timezone-aware UTC expiration timestamp."""
    return utc_now() + timedelta(minutes=minutes)
