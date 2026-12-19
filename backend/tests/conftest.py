from __future__ import annotations

import os
from collections.abc import Generator

os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["REDIS_ENABLED"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["JWT_SECRET_KEY"] = "test-access-secret-key-for-pulsechat-pytest-12345"
os.environ["JWT_REFRESH_SECRET_KEY"] = "test-refresh-secret-key-for-pulsechat-pytest-67890"
os.environ["UPLOAD_DIR"] = "./test_uploads"

import shutil
from pathlib import Path

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base, get_db, reset_engine
from app.main import create_app
from app.services.redis_service import set_sync_redis

_ENGINE = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
_SessionLocal = sessionmaker(bind=_ENGINE, autocommit=False, autoflush=False)


@pytest.fixture(autouse=True)
def clean_env() -> Generator[None, None, None]:
    get_settings.cache_clear()
    Base.metadata.drop_all(bind=_ENGINE)
    Base.metadata.create_all(bind=_ENGINE)
    reset_engine(_ENGINE)
    fake = fakeredis.FakeRedis(decode_responses=True)
    set_sync_redis(fake)
    yield
    fake.flushall()
    set_sync_redis(None)
    upload_dir = Path("./test_uploads")
    if upload_dir.exists():
        shutil.rmtree(upload_dir, ignore_errors=True)


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    app = create_app()

    def _override_db() -> Generator[Session, None, None]:
        db = _SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


def register_user(client: TestClient, username: str, email: str, display_name: str, password: str = "StrongPass123!") -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "display_name": display_name,
            "password": password,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()
