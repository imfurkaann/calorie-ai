"""
CaloriAI — Security Module
============================
Handles API key generation/verification, JWT creation/validation,
and password hashing. All auth logic is centralized here.
"""

import secrets
import string
from datetime import datetime, timedelta, timezone
from typing import Optional

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings
from app.core.exceptions import AuthenticationError
from app.core.logging import get_logger

logger = get_logger(__name__)

# ──────────────────────────────────────────────────────────────
import bcrypt

def hash_secret(secret: str) -> str:
    """Hash a secret (API key or password) using bcrypt."""
    # Truncate to 72 bytes just in case, though our API keys are shorter
    secret_bytes = secret.encode("utf-8")[:72]
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(secret_bytes, salt)
    return hashed.decode("utf-8")


def verify_secret(plain_secret: str, hashed_secret: str) -> bool:
    """Verify a plain secret against its bcrypt hash."""
    try:
        return bcrypt.checkpw(
            plain_secret.encode("utf-8")[:72],
            hashed_secret.encode("utf-8")
        )
    except Exception:
        return False


# ──────────────────────────────────────────────────────────────
# API Key Generation
# ──────────────────────────────────────────────────────────────

_API_KEY_ALPHABET = string.ascii_letters + string.digits


def generate_api_key() -> str:
    """
    Generate a cryptographically secure random API key.
    Format: 'cai_' prefix + 32 random alphanumeric characters.
    The prefix allows users to identify CaloriAI keys at a glance.
    """
    random_part = "".join(
        secrets.choice(_API_KEY_ALPHABET)
        for _ in range(settings.API_KEY_LENGTH)
    )
    return f"cai_{random_part}"


# ──────────────────────────────────────────────────────────────
# JWT Tokens
# ──────────────────────────────────────────────────────────────

def create_access_token(
    subject: str,
    expires_delta: Optional[timedelta] = None,
    additional_claims: Optional[dict] = None,
) -> str:
    """
    Create a signed JWT access token.

    Args:
        subject: The token subject (typically user_id as string).
        expires_delta: Custom expiry duration. Defaults to settings value.
        additional_claims: Extra claims to embed in the token payload.

    Returns:
        Signed JWT string.
    """
    now = datetime.now(tz=timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.JWT_EXPIRE_MINUTES))

    payload = {
        "sub": str(subject),
        "iat": now,
        "exp": expire,
        "iss": settings.APP_NAME,
    }
    if additional_claims:
        payload.update(additional_claims)

    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """
    Decode and validate a JWT access token.

    Args:
        token: The raw JWT string.

    Returns:
        The decoded payload dictionary.

    Raises:
        AuthenticationError: If the token is invalid, expired, or tampered with.
    """
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        if not payload.get("sub"):
            raise AuthenticationError("Token is missing subject claim.")
        return payload
    except JWTError as exc:
        logger.warning("jwt_decode_failed", error=str(exc))
        raise AuthenticationError("Invalid or expired authentication token.") from exc
