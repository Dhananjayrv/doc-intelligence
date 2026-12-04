"""JWT token handling utilities."""

from __future__ import annotations

from app.core import security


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
    return security.decode_token(token, expected_type)