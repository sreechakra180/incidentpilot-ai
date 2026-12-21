"""IncidentPilot AI — FastAPI application entry point."""
from __future__ import annotations

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.routes import apps, auth, cyberwave, incidents, ingest, ml, monitoring, olostep, orgs, physical
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.tracing import configure_tracing
from app.database.session import init_db
from app.integrations.cyberwave.client import (
    CyberwaveAuthError,
    CyberwaveError,
    CyberwaveNotConfigured,
    CyberwaveUnavailable,
    SafetyViolation,
)
from app.integrations.cyberwave.inspection import MissionError
from app.integrations.olostep.client import (
    OlostepAuthError,
    OlostepError,
    OlostepNotConfigured,
    OlostepNotFound,
    OlostepRateLimited,
)
from app.monitoring.metrics_collector import HTTP_LATENCY, request_stats
from app.services.connector_service import connector_poller
from app.services.monitoring_engine import monitoring_engine
from app.services.physical_service import physical_collector
from app.services.remediation_service import RemediationError

settings = get_settings()
configure_logging(settings.log_level, settings.loki_url)
log = get_logger("incidentpilot")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    if physical_collector not in monitoring_engine.extra_collectors:
        monitoring_engine.extra_collectors.append(physical_collector)
    monitoring_engine.bootstrap()
    if settings.monitoring_enabled:
        monitoring_engine.start()
        connector_poller.start()
    if settings.environment == "production":
        if "dev-only" in settings.jwt_secret:
            log.warning("SECURITY WARNING: JWT_SECRET is still using the default dev secret in production!")
        if not settings.auth_required:
            log.warning("SECURITY WARNING: AUTH_REQUIRED=false in production; set AUTH_REQUIRED=true.")
        if settings.demo_mode:
            log.warning("CONFIG WARNING: DEMO_MODE=true in production; set DEMO_MODE=false for real customer telemetry.")
    log.info("IncidentPilot AI started (demo_mode=%s, auth_required=%s, olostep=%s, cyberwave=%s, llm=%s)",
             settings.demo_mode, settings.auth_required, settings.olostep_configured,
             settings.cyberwave_configured, settings.llm_configured)
    yield
    await connector_poller.stop()
    await monitoring_engine.stop()


app = FastAPI(title="IncidentPilot AI", version=monitoring.APP_VERSION,
              description="Autonomous AI SRE & intelligent incident response platform", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list,
                   allow_origin_regex=settings.cors_origin_regex or None, allow_credentials=False,
                   allow_methods=["GET", "POST", "PATCH", "DELETE"],
                   allow_headers=["Content-Type", "X-API-Key", "Authorization", "X-Org-Id", "X-Ingestion-Token"])
configure_tracing(app, settings.otel_exporter_otlp_endpoint)


@app.middleware("http")
async def timing(request: Request, call_next):
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        elapsed = time.perf_counter() - start
        route = request.scope.get("route")
        path = getattr(route, "path", "unmatched")
        if path != "/metrics":
            HTTP_LATENCY.labels(request.method, path, str(status)).observe(elapsed)
            request_stats.record(elapsed * 1000, status)


def _err(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


_ERRORS: list[tuple[type[Exception], int, str]] = [
    (OlostepNotConfigured, 503, "olostep_not_configured"),
    (OlostepAuthError, 502, "olostep_auth_error"),
    (OlostepRateLimited, 429, "olostep_rate_limited"),
    (OlostepNotFound, 404, "olostep_not_found"),
    (OlostepError, 502, "olostep_error"),
    (CyberwaveNotConfigured, 503, "cyberwave_not_configured"),
    (CyberwaveAuthError, 502, "cyberwave_auth_error"),
    (SafetyViolation, 403, "safety_violation"),
    (CyberwaveUnavailable, 503, "cyberwave_unavailable"),
    (CyberwaveError, 502, "cyberwave_error"),
    (RemediationError, 400, "remediation_rejected"),
    (MissionError, 400, "mission_rejected"),
]


def _register(exc_type: type[Exception], status: int, code: str) -> None:
    async def handler(_: Request, exc: Exception):
        return _err(status, code, str(exc))
    app.add_exception_handler(exc_type, handler)


for _t, _s, _c in _ERRORS:
    _register(_t, _s, _c)


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception):
    log.exception("unhandled error")
    return _err(500, "internal_error", "Internal server error")


for r in (auth.router, orgs.router, apps.router, ingest.router, monitoring.router, incidents.router, olostep.router, ml.router, cyberwave.router, physical.router):
    app.include_router(r)


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
