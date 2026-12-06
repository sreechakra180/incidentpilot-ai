"""Test configuration: isolated SQLite DB, no background loop, no real external calls.

Real credentials in backend/.env are captured BEFORE being blanked so that opt-in live tests
(RUN_LIVE_TESTS=1) can use them; every other test runs against mocks.
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.core.config import Settings, get_settings  # noqa: E402

_real = Settings()
REAL_OLOSTEP_KEY = _real.olostep_api_key
REAL_CYBERWAVE_KEY = _real.cyberwave_api_key

_tmp = Path(tempfile.mkdtemp(prefix="incidentpilot-tests-"))
os.environ.update({
    "DATABASE_URL": f"sqlite:///{(_tmp / 'test.db').as_posix()}",
    "MODEL_DIR": str(_tmp / "models"),
    "MONITORING_ENABLED": "false",
    "OLOSTEP_API_KEY": "",
    "CYBERWAVE_API_KEY": "",
    "ANTHROPIC_API_KEY": "",
    "LLM_API_KEY": "",
    "REDIS_URL": "",
    "LOKI_URL": "",
    "OTEL_EXPORTER_OTLP_ENDPOINT": "",
    "APP_API_KEY": "",
    "INCIDENT_MIN_ANOMALIES": "3",
    "VERIFICATION_TICKS": "4",
})
get_settings.cache_clear()

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def settings_env(monkeypatch):
    """Set env vars for one test and refresh cached settings."""
    def _set(**kv):
        for k, v in kv.items():
            monkeypatch.setenv(k, str(v))
        get_settings.cache_clear()
    yield _set
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _refresh_settings():
    yield
    get_settings.cache_clear()


def _clean_telemetry():
    """Each scenario test starts from empty telemetry and no open incidents (no cross-test evidence)."""
    from sqlalchemy import delete, update

    from app.database.models import Anomaly, Incident, LogRecord, MetricSample, PhysicalAnomaly, PhysicalTelemetry
    from app.database.session import session_scope

    with session_scope() as db:
        for model in (Anomaly, PhysicalAnomaly, PhysicalTelemetry, LogRecord, MetricSample):
            db.execute(delete(model))
        db.execute(update(Incident).where(Incident.status != "resolved").values(status="closed"))


@pytest.fixture
def fresh_sim():
    """Reset the simulated environment between scenario tests."""
    from app.services.physical_service import physical_collector
    from app.services.registry import simulator

    simulator.reset()
    physical_collector.sim.restore_cooling()
    _clean_telemetry()
    yield simulator
    simulator.reset()
    physical_collector.sim.restore_cooling()
