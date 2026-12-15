"""Phase 1 tests: authentication, sessions, CSRF, lockout, password reset, security headers, migrations."""

import os
from pathlib import Path

from fastapi.testclient import TestClient

from alembic import command
from alembic.config import Config
from app.core.config import get_settings
from app.core.rate_limit import rate_limiter
from app.services.auth_service import set_reset_token_sink
from tests.conftest import register_and_login


def test_health_and_security_headers(client: TestClient):
    live = client.get("/api/v1/health/live")
    assert live.status_code == 200
    assert live.json()["status"] == "ok"
    assert live.headers["X-Content-Type-Options"] == "nosniff"
    assert live.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'none'" in live.headers["Content-Security-Policy"]

    ready = client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "connected"


def test_register_login_me_logout_and_csrf(client: TestClient):
    # Weak password rejected
    weak = client.post(
        "/api/v1/auth/register",
        json={"email": "weak@example.com", "password": "password", "full_name": "Weak"},
    )
    assert weak.status_code == 422

    # Register and login
    auth = register_and_login(client, email="alice@example.com")
    assert "password_hash" not in auth["user"]
    assert auth["user"]["email"] == "alice@example.com"

    # Duplicate registration rejected
    dup = client.post(
        "/api/v1/auth/register",
        json={"email": "ALICE@example.com", "password": "StrongPass!2026", "full_name": "Dup"},
    )
    assert dup.status_code == 409

    # /me succeeds with cookie
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "alice@example.com"

    # State-changing request without CSRF fails
    bad_profile = client.patch("/api/v1/auth/profile", json={"full_name": "Alice Updated"})
    assert bad_profile.status_code == 403

    # With valid CSRF succeeds
    good_profile = client.patch(
        "/api/v1/auth/profile",
        json={"full_name": "Alice Updated", "organization": "DataTrust Labs"},
        headers={"X-CSRF-Token": auth["csrf_token"]},
    )
    assert good_profile.status_code == 200
    assert good_profile.json()["full_name"] == "Alice Updated"

    # Logout invalidates session
    out = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": auth["csrf_token"]})
    assert out.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_login_progressive_lockout_and_rate_limit(client: TestClient):
    client.post(
        "/api/v1/auth/register",
        json={"email": "lock@example.com", "password": "StrongPass!2026", "full_name": "Lock User"},
    )
    for _ in range(5):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": "lock@example.com", "password": "WrongPassword!1"},
        )
        assert resp.status_code == 401

    # 6th attempt even with correct password is locked
    locked = client.post(
        "/api/v1/auth/login",
        json={"email": "lock@example.com", "password": "StrongPass!2026"},
    )
    assert locked.status_code == 429
    assert "Retry-After" in locked.headers

    # Reset rate limiter and verify rate limit triggers when exceeded
    rate_limiter.reset()
    os.environ["RATE_LIMIT_AUTH_PER_MINUTE"] = "2"
    get_settings.cache_clear()
    try:
        r1 = client.post("/api/v1/auth/password-reset/request", json={"email": "nobody@example.com"})
        r2 = client.post("/api/v1/auth/password-reset/request", json={"email": "nobody@example.com"})
        r3 = client.post("/api/v1/auth/password-reset/request", json={"email": "nobody@example.com"})
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r3.status_code == 429
    finally:
        os.environ["RATE_LIMIT_AUTH_PER_MINUTE"] = "50"
        get_settings.cache_clear()


def test_password_reset_single_use_and_session_revocation(client: TestClient):
    captured: list[tuple[str, str]] = []
    set_reset_token_sink(lambda email, token: captured.append((email, token)))
    try:
        register_and_login(client, email="reset@example.com", password="OldStrongPass!123")
        assert client.get("/api/v1/auth/me").status_code == 200

        req = client.post("/api/v1/auth/password-reset/request", json={"email": "reset@example.com"})
        assert req.status_code == 200
        assert len(captured) == 1
        token = captured[0][1]

        # Confirm reset
        conf = client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": token, "new_password": "NewStrongPass!456"},
        )
        assert conf.status_code == 200

        # Old session was revoked
        assert client.get("/api/v1/auth/me").status_code == 401

        # Token cannot be reused
        reuse = client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": token, "new_password": "AnotherStrong!789"},
        )
        assert reuse.status_code == 400

        # New password works
        login_new = client.post(
            "/api/v1/auth/login",
            json={"email": "reset@example.com", "password": "NewStrongPass!456"},
        )
        assert login_new.status_code == 200
    finally:
        set_reset_token_sink(None)


def test_alembic_upgrade_and_downgrade(tmp_path: Path):
    db_path = tmp_path / "alembic_test.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    get_settings.cache_clear()
    alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    command.upgrade(alembic_cfg, "head")
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")
    get_settings.cache_clear()
