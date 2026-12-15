"""Authentication, progressive lockout, session lifecycle, and single-use password reset."""

import logging
import uuid
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import (
    expires_in_minutes,
    generate_token,
    hash_password,
    hash_token,
    needs_rehash,
    utc_now,
    verify_password,
)
from app.models.user import PasswordResetToken, User, UserSession
from app.schemas.auth import RegisterRequest
from app.services.audit import record_audit

logger = logging.getLogger(__name__)

# Optional in-process callback for test inspection of password reset tokens (never used in production)
_reset_token_sink = None


def set_reset_token_sink(callback) -> None:
    """Register a test-only sink to capture issued reset tokens without exposing them in API/logs."""
    global _reset_token_sink
    _reset_token_sink = callback


def register_user(
    db: Session,
    payload: RegisterRequest,
    ip_address: str | None = None,
) -> User:
    email_norm = payload.email.lower().strip()
    existing = db.scalar(select(User).where(User.email == email_norm))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=email_norm,
        full_name=payload.full_name,
        organization=payload.organization,
        password_hash=hash_password(payload.password),
        role="analyst",
        is_active=True,
    )
    db.add(user)
    db.flush()

    record_audit(
        db,
        action="auth.register",
        user_id=user.id,
        resource_type="user",
        resource_id=str(user.id),
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(
    db: Session,
    *,
    email: str,
    password: str,
    settings: Settings,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[User, UserSession, str]:
    email_norm = email.lower().strip()
    user = db.scalar(select(User).where(User.email == email_norm))
    now = utc_now()

    if user is None:
        # Constant-ish work to mitigate timing user enumeration
        verify_password(password, hash_password("dummy-timing-guard-string-!1Aa"))
        record_audit(
            db,
            action="auth.login_failed",
            outcome="failure",
            ip_address=ip_address,
            details={"reason": "unknown_account"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled.",
        )

    if user.locked_until is not None and user.locked_until > now:
        retry_seconds = max(1, int((user.locked_until - now).total_seconds()))
        record_audit(
            db,
            action="auth.login_locked",
            user_id=user.id,
            outcome="failure",
            ip_address=ip_address,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Account temporarily locked due to repeated failed attempts. Try again in {retry_seconds}s.",
            headers={"Retry-After": str(retry_seconds)},
        )

    if not verify_password(password, user.password_hash):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= settings.AUTH_LOCKOUT_THRESHOLD:
            exponent = min(user.failed_login_attempts - settings.AUTH_LOCKOUT_THRESHOLD, 5)
            lock_seconds = settings.AUTH_LOCKOUT_BASE_SECONDS * (2**exponent)
            user.locked_until = now + timedelta(seconds=lock_seconds)
        record_audit(
            db,
            action="auth.login_failed",
            user_id=user.id,
            outcome="failure",
            ip_address=ip_address,
            details={"failed_attempts": user.failed_login_attempts},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    # Successful authentication: reset lockout & upgrade hash if needed
    user.failed_login_attempts = 0
    user.locked_until = None
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    raw_session_token = generate_token(32)
    csrf_token = generate_token(24)
    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(raw_session_token, settings.SECRET_KEY),
        csrf_token=csrf_token,
        ip_address=ip_address,
        user_agent=(user_agent or "")[:500] or None,
        expires_at=expires_in_minutes(settings.SESSION_TTL_MINUTES),
    )
    db.add(session)
    db.flush()

    record_audit(
        db,
        action="auth.login_success",
        user_id=user.id,
        resource_type="session",
        resource_id=str(session.id),
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(session)
    return user, session, raw_session_token


def revoke_session(
    db: Session,
    *,
    session: UserSession,
    ip_address: str | None = None,
) -> None:
    session.revoked_at = utc_now()
    record_audit(
        db,
        action="auth.logout",
        user_id=session.user_id,
        resource_type="session",
        resource_id=str(session.id),
        ip_address=ip_address,
    )
    db.commit()


def revoke_all_user_sessions(
    db: Session,
    *,
    user_id: uuid.UUID,
    except_session_id: uuid.UUID | None = None,
) -> int:
    stmt = (
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utc_now())
    )
    if except_session_id is not None:
        stmt = stmt.where(UserSession.id != except_session_id)
    res = db.execute(stmt)
    db.commit()
    return int(res.rowcount or 0)


def create_password_reset(
    db: Session,
    *,
    email: str,
    settings: Settings,
    ip_address: str | None = None,
) -> None:
    email_norm = email.lower().strip()
    user = db.scalar(select(User).where(User.email == email_norm, User.is_active.is_(True)))
    if user is None:
        record_audit(
            db,
            action="auth.password_reset_requested",
            outcome="ignored",
            ip_address=ip_address,
        )
        db.commit()
        return

    # Invalidate prior unused tokens for this user
    db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
        .values(used_at=utc_now())
    )

    raw_token = generate_token(32)
    reset_entry = PasswordResetToken(
        user_id=user.id,
        token_hash=hash_token(raw_token, settings.SECRET_KEY),
        expires_at=expires_in_minutes(settings.PASSWORD_RESET_TTL_MINUTES),
    )
    db.add(reset_entry)
    record_audit(
        db,
        action="auth.password_reset_requested",
        user_id=user.id,
        resource_type="user",
        resource_id=str(user.id),
        ip_address=ip_address,
    )
    db.commit()

    if settings.ENVIRONMENT != "production" and _reset_token_sink is not None:
        _reset_token_sink(user.email, raw_token)
    else:
        # In production, hook into an encrypted transactional email provider (SMTP/SES) without logging token
        logger.info("Password reset token generated for user", extra={"user_id": str(user.id)})


def confirm_password_reset(
    db: Session,
    *,
    raw_token: str,
    new_password: str,
    settings: Settings,
    ip_address: str | None = None,
) -> None:
    token_digest = hash_token(raw_token, settings.SECRET_KEY)
    now = utc_now()
    entry = db.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == token_digest)
    )

    if entry is None or entry.used_at is not None or entry.expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token.",
        )

    user = db.get(User, entry.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token.",
        )

    entry.used_at = now
    user.password_hash = hash_password(new_password)
    user.failed_login_attempts = 0
    user.locked_until = None

    # Revoke all existing sessions on password reset
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    record_audit(
        db,
        action="auth.password_reset_confirmed",
        user_id=user.id,
        resource_type="user",
        resource_id=str(user.id),
        ip_address=ip_address,
    )
    db.commit()


def change_user_password(
    db: Session,
    *,
    user: User,
    current_session: UserSession,
    current_password: str,
    new_password: str,
    ip_address: str | None = None,
) -> None:
    if not verify_password(current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect.",
        )
    user.password_hash = hash_password(new_password)
    revoke_all_user_sessions(db, user_id=user.id, except_session_id=current_session.id)
    record_audit(
        db,
        action="auth.password_changed",
        user_id=user.id,
        resource_type="user",
        resource_id=str(user.id),
        ip_address=ip_address,
    )
    db.commit()
