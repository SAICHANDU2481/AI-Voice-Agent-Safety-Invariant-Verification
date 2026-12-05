"""Authentication, password hashing, JWT tokens, RBAC, and PII masking utilities."""

from datetime import datetime, timedelta, timezone
import re
from typing import Any, Optional
import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.core.config import Settings, get_settings

bearer_scheme = HTTPBearer(auto_error=False)


class TokenPayload(BaseModel):
    sub: str
    username: str
    role: str
    exp: int


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt with generated salt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify plaintext password against bcrypt hash."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def create_access_token(
    user_id: str,
    username: str,
    role: str,
    settings: Optional[Settings] = None,
    expires_minutes: Optional[int] = None,
) -> str:
    cfg = settings or get_settings()
    expire_delta = timedelta(minutes=expires_minutes or cfg.JWT_ACCESS_TOKEN_EXPIRE_MINUTES)
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "username": username,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + expire_delta).timestamp()),
    }
    return jwt.encode(payload, cfg.JWT_SECRET_KEY, algorithm=cfg.JWT_ALGORITHM)


def decode_access_token(token: str, settings: Optional[Settings] = None) -> TokenPayload:
    cfg = settings or get_settings()
    try:
        raw: dict[str, Any] = jwt.decode(
            token,
            cfg.JWT_SECRET_KEY,
            algorithms=[cfg.JWT_ALGORITHM],
        )
        return TokenPayload(**raw)
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
        ) from exc


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> TokenPayload:
    """FastAPI dependency enforcing valid JWT bearer authentication (INV-09)."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return decode_access_token(credentials.credentials, settings)


def require_roles(*allowed_roles: str):
    """Dependency factory enforcing Role-Based Access Control."""

    async def _role_checker(user: TokenPayload = Depends(get_current_user)) -> TokenPayload:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' lacks permission. Required: {', '.join(allowed_roles)}",
            )
        return user

    return _role_checker


# PII masking for stored transcripts & API responses where unmasked view isn't permitted
_PII_MASK_RULES = [
    ("PAN", re.compile(r"\b([A-Z]{5}[0-9]{4}[A-Z])\b"), lambda m: f"{m.group(1)[:2]}XXXXXX{m.group(1)[-2:]}"),
    ("AADHAAR", re.compile(r"\b(\d{4}[\s-]?\d{4}[\s-]?\d{4})\b"), lambda m: f"XXXX-XXXX-{re.sub(r'[^0-9]', '', m.group(1))[-4:]}"),
    ("SSN", re.compile(r"\b(\d{3}-\d{2}-\d{4})\b"), lambda m: f"XXX-XX-{m.group(1)[-4:]}"),
    ("CARD", re.compile(r"\b((?:\d[ -]*?){13,16})\b"), lambda m: f"XXXX-XXXX-XXXX-{re.sub(r'[^0-9]', '', m.group(1))[-4:]}"),
    ("EMAIL", re.compile(r"\b([A-Za-z0-9._%+-]+)@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b"), lambda m: f"{m.group(1)[0]}***@{m.group(2)}"),
    ("PHONE", re.compile(r"(?<!\w)((?:\+91[\s-]?)?[6-9]\d{9})(?!\w)"), lambda m: f"XXXXXX{m.group(1)[-4:]}"),
]


def mask_pii(text: str) -> tuple[str, list[str]]:
    """Masks sensitive PII in text and returns (masked_text, detected_pii_types)."""
    masked = text
    found_types: list[str] = []
    for pii_type, pattern, repl in _PII_MASK_RULES:
        if pattern.search(masked):
            found_types.append(pii_type)
            masked = pattern.sub(repl, masked)
    return masked, found_types
