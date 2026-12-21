"""Application configuration loaded from environment variables / backend/.env."""
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env", BACKEND_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "IncidentPilot AI"
    environment: str = "development"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173,http://localhost:3000"
    cors_origin_regex: str = ""  # e.g. https://incidentpilot-.*\.vercel\.app for Vercel preview URLs
    # Optional shared secret required on mutating endpoints (approve/execute). Empty = disabled.
    app_api_key: str = ""
    # SaaS Auth & Multi-tenancy
    jwt_secret: str = "dev-only-change-in-production-incidentpilot-secret"
    jwt_access_minutes: int = 60
    jwt_refresh_days: int = 7
    auth_required: bool = False  # Set true in multi-tenant production to require JWT on all API routes
    ingestion_rate_limit_per_min: int = 120

    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'incidentpilot.db').as_posix()}"
    redis_url: str = ""

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        """Hosted Postgres URLs (Render, Neon, ...) use postgres:// or postgresql://; use the installed psycopg 3 driver."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    # Monitoring loop
    monitoring_enabled: bool = True
    demo_mode: bool = True  # simulated telemetry for demo services
    tick_seconds: float = Field(default=5.0, ge=0.5)
    incident_min_anomalies: int = 3  # anomalous samples in the window before opening an incident
    incident_window: int = 5
    verification_ticks: int = 4  # samples to wait after remediation before verifying

    # Connectors (Prometheus / Loki / Elasticsearch / Kubernetes). Private addresses are refused by default so a
    # tenant cannot reach the server's own network; enable only on a self-hosted, single-tenant install.
    allow_private_integration_urls: bool = False

    # Olostep
    olostep_api_key: str = ""
    olostep_base_url: str = "https://api.olostep.com/v1"
    olostep_timeout_seconds: float = 60.0
    olostep_max_retries: int = 3
    olostep_research_enabled: bool = True

    # LLM (optional; agents work deterministically without it)
    anthropic_api_key: str = Field(default="", validation_alias=AliasChoices("ANTHROPIC_API_KEY", "LLM_API_KEY"))
    llm_model: str = "claude-sonnet-4-20250514"
    llm_timeout_seconds: float = 45.0

    # Cyberwave (Physical Infrastructure Intelligence). Separate credential from Olostep / LLM.
    cyberwave_api_key: str = ""
    cyberwave_base_url: str = "https://api.cyberwave.com"
    cyberwave_workspace_id: str = ""
    cyberwave_environment_id: str = ""
    cyberwave_robot_registry_id: str = "unitree/go2"
    cyberwave_camera_registry_id: str = "cyberwave/standard-cam"
    # preview = free kinematic Playground runtime; simulation = billable MuJoCo (needs explicit opt-in)
    cyberwave_control_mode: str = "preview"
    cyberwave_allow_billable_simulation: bool = False
    cyberwave_allow_live_hardware: bool = False  # never honoured automatically; see inspection.py
    cyberwave_a2a_enabled: bool = False
    cyberwave_max_move_m: float = Field(default=2.0, gt=0, le=5.0)
    cyberwave_mission_timeout_s: float = 90.0

    # Physical telemetry (DEMO thresholds, not universal safety standards)
    physical_sim_enabled: bool = True
    rack_temp_min_c: float = 20.0
    rack_temp_max_c: float = 25.0
    humidity_min_pct: float = 40.0
    humidity_max_pct: float = 60.0
    vibration_max_mm_s: float = 2.8

    # Observability
    loki_url: str = ""  # e.g. http://loki:3100
    otel_exporter_otlp_endpoint: str = ""

    model_dir: str = str(BACKEND_DIR / "data" / "models")

    @property
    def olostep_configured(self) -> bool:
        return bool(self.olostep_api_key.strip())

    @property
    def cyberwave_configured(self) -> bool:
        return bool(self.cyberwave_api_key.strip())

    @property
    def llm_configured(self) -> bool:
        return bool(self.anthropic_api_key.strip())

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
