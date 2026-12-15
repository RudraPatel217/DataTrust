"""Authentication, session management, profile, and password reset endpoints."""

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    get_client_ip,
    get_current_session,
    rate_limit_auth,
    require_csrf,
)
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.security import utc_now
from app.models.user import User, UserSession
from app.schemas.auth import (
    AuthSessionResponse,
    ChangePasswordRequest,
    CsrfResponse,
    LoginRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    SessionInfo,
    UserPublic,
)
from app.schemas.common import MessageResponse
from app.services.audit import record_audit
from app.services.auth_service import (
    authenticate_user,
    change_user_password,
    confirm_password_reset,
    create_password_reset,
    register_user,
    revoke_all_user_sessions,
    revoke_session,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.SESSION_TTL_MINUTES * 60,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path="/",
    )


def _clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.SESSION_COOKIE_NAME,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path="/",
    )


@router.post(
    "/register",
    response_model=UserPublic,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_auth)],
)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> UserPublic:
    user = register_user(db, payload, ip_address=get_client_ip(request))
    return UserPublic.model_validate(user)


@router.post(
    "/login",
    response_model=AuthSessionResponse,
    dependencies=[Depends(rate_limit_auth)],
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    user, session, raw_token = authenticate_user(
        db,
        email=payload.email,
        password=payload.password,
        settings=settings,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    _set_session_cookie(response, raw_token, settings)
    return AuthSessionResponse(
        user=UserPublic.model_validate(user),
        csrf_token=session.csrf_token,
        expires_at=session.expires_at,
    )


@router.post("/logout", response_model=MessageResponse)
def logout(
    request: Request,
    response: Response,
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    _, session = auth
    revoke_session(db, session=session, ip_address=get_client_ip(request))
    _clear_session_cookie(response, settings)
    return MessageResponse(message="Logged out successfully.")


@router.get("/csrf", response_model=CsrfResponse)
def get_csrf_token(
    auth: tuple[User, UserSession] = Depends(get_current_session),
) -> CsrfResponse:
    _, session = auth
    return CsrfResponse(csrf_token=session.csrf_token)


@router.get("/me", response_model=AuthSessionResponse)
def get_me(
    auth: tuple[User, UserSession] = Depends(get_current_session),
) -> AuthSessionResponse:
    user, session = auth
    return AuthSessionResponse(
        user=UserPublic.model_validate(user),
        csrf_token=session.csrf_token,
        expires_at=session.expires_at,
    )


@router.patch("/profile", response_model=UserPublic)
def update_profile(
    payload: ProfileUpdateRequest,
    request: Request,
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> UserPublic:
    user, _ = auth
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.organization is not None:
        user.organization = payload.organization.strip() or None
    record_audit(
        db,
        action="auth.profile_updated",
        user_id=user.id,
        resource_type="user",
        resource_id=str(user.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return UserPublic.model_validate(user)


@router.post("/password/change", response_model=MessageResponse)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> MessageResponse:
    user, session = auth
    change_user_password(
        db,
        user=user,
        current_session=session,
        current_password=payload.current_password,
        new_password=payload.new_password,
        ip_address=get_client_ip(request),
    )
    return MessageResponse(message="Password updated. Other sessions have been signed out.")


@router.post(
    "/password-reset/request",
    response_model=MessageResponse,
    dependencies=[Depends(rate_limit_auth)],
)
def request_password_reset(
    payload: PasswordResetRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    create_password_reset(
        db,
        email=payload.email,
        settings=settings,
        ip_address=get_client_ip(request),
    )
    return MessageResponse(
        message="If an active account matches that email, password reset instructions have been issued."
    )


@router.post(
    "/password-reset/confirm",
    response_model=MessageResponse,
    dependencies=[Depends(rate_limit_auth)],
)
def confirm_reset(
    payload: PasswordResetConfirmRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    confirm_password_reset(
        db,
        raw_token=payload.token,
        new_password=payload.new_password,
        settings=settings,
        ip_address=get_client_ip(request),
    )
    return MessageResponse(message="Password has been reset. Please log in with your new password.")


@router.get("/sessions", response_model=list[SessionInfo])
def list_sessions(
    auth: tuple[User, UserSession] = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> list[SessionInfo]:
    user, current_session = auth
    now = utc_now()
    rows = db.scalars(
        select(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .order_by(UserSession.last_seen_at.desc())
    ).all()
    results = []
    for s in rows:
        info = SessionInfo.model_validate(s)
        info.is_current = s.id == current_session.id
        results.append(info)
    return results


@router.post("/sessions/revoke-others", response_model=MessageResponse)
def revoke_other_sessions(
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> MessageResponse:
    user, current_session = auth
    count = revoke_all_user_sessions(
        db, user_id=user.id, except_session_id=current_session.id
    )
    return MessageResponse(message=f"Revoked {count} other active session(s).")
