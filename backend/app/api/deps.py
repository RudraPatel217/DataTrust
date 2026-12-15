"""FastAPI dependencies for authentication, CSRF protection, rate limiting, and ownership checks."""

import hmac
import uuid

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.rate_limit import rate_limiter
from app.core.security import hash_token, utc_now
from app.models.dataset import Dataset, DatasetVersion
from app.models.user import User, UserSession


def get_client_ip(request: Request) -> str:
    """Extract client IP safely (first hop from X-Forwarded-For if present, else socket host)."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    if request.client and request.client.host:
        return request.client.host[:64]
    return "unknown"


def rate_limit_auth(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.check_and_record(
        f"auth:{ip}:{request.url.path}",
        limit=settings.RATE_LIMIT_AUTH_PER_MINUTE,
        window_seconds=60,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication requests. Please wait before retrying.",
            headers={"Retry-After": str(retry_after)},
        )


def rate_limit_api(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.check_and_record(
        f"api:{ip}",
        limit=settings.RATE_LIMIT_API_PER_MINUTE,
        window_seconds=60,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded.",
            headers={"Retry-After": str(retry_after)},
        )


def get_current_session(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> tuple[User, UserSession]:
    raw_token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    token_digest = hash_token(raw_token, settings.SECRET_KEY)
    now = utc_now()
    session = db.scalar(
        select(UserSession).where(
            UserSession.token_hash == token_digest,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
    )
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is invalid or expired.",
        )

    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is inactive or unavailable.",
        )

    session.last_seen_at = now
    db.commit()
    return user, session


def get_current_user(
    auth: tuple[User, UserSession] = Depends(get_current_session),
) -> User:
    return auth[0]


def require_csrf(
    request: Request,
    auth: tuple[User, UserSession] = Depends(get_current_session),
    x_csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> tuple[User, UserSession]:
    """Enforce session-bound CSRF token verification on state-changing requests."""
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        _, session = auth
        if not x_csrf_token or not hmac.compare_digest(x_csrf_token, session.csrf_token):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid or missing CSRF token.",
            )
    return auth


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required.",
        )
    return user


def get_owned_dataset(
    dataset_id: uuid.UUID,
    db: Session,
    user: User,
) -> Dataset:
    """Fetch a non-deleted, non-expired dataset strictly owned by the authenticated user."""
    now = utc_now()
    dataset = db.scalar(
        select(Dataset).where(
            Dataset.id == dataset_id,
            Dataset.owner_id == user.id,
            Dataset.is_deleted.is_(False),
            or_(Dataset.expires_at.is_(None), Dataset.expires_at > now),
        )
    )
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )
    return dataset


def get_owned_version(
    dataset_id: uuid.UUID,
    version_id: uuid.UUID | None,
    db: Session,
    user: User,
) -> tuple[Dataset, DatasetVersion]:
    """Fetch dataset and requested (or latest) version strictly owned by user."""
    dataset = get_owned_dataset(dataset_id, db, user)
    stmt = select(DatasetVersion).where(DatasetVersion.dataset_id == dataset.id)
    if version_id is not None:
        stmt = stmt.where(DatasetVersion.id == version_id)
    else:
        stmt = stmt.order_by(DatasetVersion.version_number.desc())
    version = db.scalar(stmt)
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset version not found.",
        )
    return dataset, version
