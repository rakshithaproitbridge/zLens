"""Password hashing (bcrypt) and login tokens (JWT)."""
import uuid
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.config import get_settings

JWT_ALGORITHM = "HS256"

# Hash of a random string. Used when a login email doesn't exist so the response
# takes the same time either way (prevents discovering which emails are registered).
_DUMMY_HASH = bcrypt.hashpw(b"zlens-timing-equaliser", bcrypt.gensalt()).decode()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str | None) -> bool:
    """Check a password. If the user doesn't exist (hash is None) we still run bcrypt
    against a dummy hash so both cases take the same time, then return False."""
    try:
        matches = bcrypt.checkpw(
            password.encode("utf-8"), (password_hash or _DUMMY_HASH).encode("utf-8")
        )
    except ValueError:  # e.g. password longer than bcrypt's 72-byte limit
        return False
    return matches and password_hash is not None


def create_access_token(user_id: uuid.UUID) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(days=settings.jwt_expire_days),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> uuid.UUID | None:
    """Return the user id inside a valid, unexpired token; otherwise None."""
    try:
        payload = jwt.decode(token, get_settings().jwt_secret, algorithms=[JWT_ALGORITHM])
        return uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
