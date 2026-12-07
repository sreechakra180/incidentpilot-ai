"""Pytest fixtures for isolated IncidentPilot AI backend tests."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_TEST_DIR = Path(tempfile.mkdtemp(prefix="ip_pytest_"))
_TEST_DB = _TEST_DIR / "test_incidentpilot.db"
_TEST_MODELS = _TEST_DIR / "models"
_TEST_MODELS.mkdir(parents=True, exist_ok=True)

os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB.as_posix()}"
os.environ["REDIS_URL"] = ""
os.environ["AUTH_REQUIRED"] = "true"
os.environ["DEMO_MODE"] = "false"
os.environ["MONITORING_ENABLED"] = "false"
os.environ["TICK_SECONDS"] = "0.5"
os.environ["VERIFICATION_TICKS"] = "1"
os.environ["PHYSICAL_SIM_ENABLED"] = "false"
os.environ["OLOSTEP_RESEARCH_ENABLED"] = "false"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["OLOSTEP_API_KEY"] = ""
os.environ["JWT_SECRET"] = "pytest-jwt-secret-key-at-least-32-chars-long"
os.environ["MODEL_DIR"] = str(_TEST_MODELS)

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.database.session import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def register_org(client: TestClient, suffix: str) -> dict:
    res = client.post(
        "/api/auth/register",
        json={
            "email": f"user_{suffix}@example.com",
            "username": f"user_{suffix}",
            "full_name": f"Test User {suffix}",
            "password": "StrongPassword!2026",
            "organization_name": f"Test Org {suffix}",
        },
    )
    assert res.status_code == 201, res.text
    return res.json()
