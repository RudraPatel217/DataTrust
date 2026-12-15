"""Shared pytest fixtures for DataTrust backend tests."""

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

# Ensure test settings are configured before importing app modules
os.environ["ENVIRONMENT"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key-for-automated-suite-32-chars-min"
os.environ["COOKIE_SECURE"] = "false"
os.environ["RATE_LIMIT_AUTH_PER_MINUTE"] = "50"
os.environ["RATE_LIMIT_API_PER_MINUTE"] = "500"

from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, build_engine, get_db  # noqa: E402
from app.core.rate_limit import rate_limiter  # noqa: E402
from app.main import create_app  # noqa: E402
from app.workers.runner import job_manager  # noqa: E402


@pytest.fixture()
def test_env(tmp_path: Path):
    """Provide an isolated SQLite DB and storage directory per test."""
    db_file = tmp_path / "test_datatrust.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)

    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    os.environ["STORAGE_ROOT"] = str(storage_dir)
    get_settings.cache_clear()
    rate_limiter.reset()

    engine = build_engine(os.environ["DATABASE_URL"])
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    job_manager.set_session_factory(TestingSessionLocal)

    yield engine, TestingSessionLocal, storage_dir

    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    get_settings.cache_clear()


@pytest.fixture()
def db_session(test_env) -> Generator[Session, None, None]:
    _, TestingSessionLocal, _ = test_env
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(test_env) -> Generator[TestClient, None, None]:
    _, TestingSessionLocal, _ = test_env
    app = create_app()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def register_and_login(
    client: TestClient,
    *,
    email: str = "analyst@example.com",
    password: str = "StrongPass!2026",
    full_name: str = "Ada Analyst",
) -> dict:
    """Helper to register a user, log in, and return auth headers + user payload."""
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": full_name, "organization": "Acme"},
    )
    assert reg.status_code == 201, reg.text
    login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    data = login.json()
    return {"csrf_token": data["csrf_token"], "user": data["user"]}
