"""Security utilities: password hashing, validation, encryption, and JWT tokens."""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import argon2
import jwt
import pyotp
from argon2 import PasswordHasher
from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings

# Argon2id hasher with secure defaults
_ph = PasswordHasher(
    time_cost=3,        # iterations
    memory_cost=65536,  # 64 MB
    parallelism=4,      # threads
    hash_len=32,        # hash length
    salt_len=16,        # salt length
)


def hash_password(password: str) -> str:
    """Hash a password using Argon2id."""
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against its hash."""
    try:
        return _ph.verify(password_hash, password)
    except argon2.exceptions.VerifyMismatchError:
        return False
    except argon2.exceptions.VerificationError:
        return False


def validate_password_strength(password: str) -> list[str]:
    """Validate password strength. Returns list of problems (empty if OK)."""
    problems = []
    if len(password) < 10:
        problems.append("at least 10 characters")
    if not any(c.isupper() for c in password):
        problems.append("at least one uppercase letter")
    if not any(c.islower() for c in password):
        problems.append("at least one lowercase letter")
    if not any(c.isdigit() for c in password):
        problems.append("at least one digit")
    if not any(not c.isalnum() for c in password):
        problems.append("at least one special character")
    return problems


def password_needs_rehash(password_hash: str) -> bool:
    """Check if password hash needs rehashing (e.g., parameters changed)."""
    try:
        return _ph.check_needs_rehash(password_hash)
    except Exception:
        return True


def new_token(length: int = 32) -> str:
    """Generate a secure random URL-safe token."""
    return secrets.token_urlsafe(length)


def sha256_hex(data: str) -> str:
    """Return SHA256 hash of data as hex string."""
    return hashlib.sha256(data.encode()).hexdigest()


# JWT token handling
def _get_jwt_secret() -> str:
    """Get JWT secret from settings."""
    settings = get_settings()
    return settings.jwt_secret


def _get_jwt_algorithm() -> str:
    """Get JWT algorithm from settings."""
    settings = get_settings()
    return getattr(settings, "jwt_algorithm", "HS256")


def create_access_token(
    user_id: str,
    session_id: str,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a JWT access token."""
    settings = get_settings()
    expire = datetime.now(UTC) + (expires_delta or timedelta(minutes=settings.access_token_ttl_minutes))
    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "type": "access",
        "exp": expire,
        "iat": datetime.now(UTC),
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm=_get_jwt_algorithm())


def create_purpose_token(
    user_id: str,
    purpose: str,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a JWT token for a specific purpose (MFA, email verification, etc.)."""
    expire = datetime.now(UTC) + (expires_delta or timedelta(hours=1))
    payload = {
        "sub": str(user_id),
        "type": purpose,
        "exp": expire,
        "iat": datetime.now(UTC),
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm=_get_jwt_algorithm())


def decode_token(token: str, expected_type: str | None = None) -> dict:
    """Decode and validate a JWT token.

    Args:
        token: The JWT token string
        expected_type: Optional expected token type for validation

    Returns:
        Decoded token payload

    Raises:
        Exception: If token is invalid or type doesn't match
    """
    try:
        payload = jwt.decode(
            token,
            _get_jwt_secret(),
            algorithms=[_get_jwt_algorithm()],
        )
    except jwt.ExpiredSignatureError as e:
        raise Exception("Token has expired") from e
    except jwt.InvalidTokenError as e:
        raise Exception("Invalid token") from e

    if expected_type and payload.get("type") != expected_type:
        raise Exception(f"Invalid token type: expected {expected_type}, got {payload.get('type')}")

    return payload


def verify_totp(secret: str, code: str, valid_window: int = 1) -> bool:
    """Verify a TOTP code against a secret."""
    totp = pyotp.TOTP(secret)
    return totp.verify(code, valid_window=valid_window)


def new_totp_secret() -> str:
    """Generate a new TOTP secret."""
    return pyotp.random_base32()


def totp_uri(secret: str, email: str, issuer: str) -> str:
    """Generate a TOTP URI for QR code."""
    return pyotp.totp.TOTP(secret).provisioning_uri(email, issuer_name=issuer)


# Encryption utilities
def encrypt_secret(plaintext: str) -> str:
    """Encrypt a secret using Fernet encryption."""
    settings = get_settings()
    if not settings.encryption_keys:
        raise ValueError("No encryption keys configured")
    # Use the first key for encryption
    key = settings.encryption_keys[0]
    f = Fernet(key.encode() if isinstance(key, str) else key)
    return f.encrypt(plaintext.encode()).decode()


def decrypt_secret(ciphertext: str, encryption_keys: list[str] | None = None) -> str | None:
    """Decrypt a secret using Fernet encryption keys.

    Args:
        ciphertext: The encrypted text (Fernet token)
        encryption_keys: List of Fernet keys (urlsafe base64). First key encrypts,
                        all keys can decrypt (for rotation). If not provided,
                        will be loaded from settings.

    Returns:
        Decrypted plaintext string, or None if ciphertext is None/empty.

    Raises:
        ValueError: If no valid encryption keys available or decryption fails.
    """
    if not ciphertext:
        return None

    settings = get_settings()
    keys = encryption_keys or settings.encryption_keys
    if not keys:
        raise ValueError("No encryption keys configured")

    last_error = None
    for key in keys:
        try:
            f = Fernet(key.encode() if isinstance(key, str) else key)
            return f.decrypt(ciphertext.encode()).decode()
        except (InvalidToken, ValueError, TypeError) as e:
            last_error = e
            continue

    raise ValueError(f"Failed to decrypt secret: {last_error}")


def generate_api_key() -> str:
    """Generate a secure API key."""
    return "dki_" + new_token(32)


def new_token(length: int = 32) -> str:
    """Generate a secure random URL-safe token."""
    return secrets.token_urlsafe(length)


def sha256_hex(data: str) -> str:
    """Return SHA256 hash of data as hex string."""
    return hashlib.sha256(data.encode()).hexdigest()