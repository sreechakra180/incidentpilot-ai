# IncidentPilot AI — Render Environment Variables & Deployment Reference

All variable names below are verified directly against `backend/app/core/config.py`, `backend/app/agents/llm.py`, `frontend/src/services/api.ts`, and `frontend/src/layouts/AppLayout.tsx`.

---

## 1. Environment Variable Classification

### A. Backend Required Variables (Production)
| Variable | Required | Purpose | Where to Obtain | Service | Secret |
|---|---|---|---|---|---|
| `ENVIRONMENT` | Yes | Enables production mode (hides dev verification tokens) | Set `production` | `incidentpilot-api` | No |
| `AUTH_REQUIRED` | Yes | Enforces JWT auth on API routes | Set `true` | `incidentpilot-api` | No |
| `JWT_SECRET` | Yes | Signs HS256 access/refresh & agent JWTs | Render `generateValue` or `openssl rand -hex 32` | `incidentpilot-api` | **Yes** |
| `DATABASE_URL` | Yes | PostgreSQL connection URL (auto-normalized to `postgresql+psycopg://`) | Render PostgreSQL (`incidentpilot-db`) | `incidentpilot-api` | **Yes** |
| `CORS_ORIGINS` | Yes | Allowed frontend origin(s) for browser API calls | Render Static Site URL | `incidentpilot-api` | No |
| `DEMO_MODE` | Yes | Disables simulated demo telemetry in production | Set `false` | `incidentpilot-api` | No |

### B. Backend Optional Variables
| Variable | Required | Default | Purpose | Service | Secret |
|---|---|---|---|---|---|
| `APP_NAME` | No | `IncidentPilot AI` | FastAPI application name | `incidentpilot-api` | No |
| `LOG_LEVEL` | No | `INFO` | Python logging level | `incidentpilot-api` | No |
| `CORS_ORIGIN_REGEX` | No | `""` | Regex for Render preview/subdomain origins | `incidentpilot-api` | No |
| `ALLOW_PRIVATE_INTEGRATION_URLS` | No | Lets connectors reach private addresses (default `false`) | Keep `false` on a multi-tenant deployment | `incidentpilot-api` | No |
| `MODEL_DIR` | No | `backend/data/models` | Directory for trained Isolation Forest `.joblib` files | `incidentpilot-api` | No |
| `MONITORING_ENABLED` | No | `true` | Enables background monitoring loop | `incidentpilot-api` | No |
| `TICK_SECONDS` | No | `5.0` | Monitoring loop interval (min `0.5`) | `incidentpilot-api` | No |
| `INCIDENT_MIN_ANOMALIES` | No | `3` | Anomalies in window required to open incident | `incidentpilot-api` | No |
| `INCIDENT_WINDOW` | No | `5` | Rolling sample window size | `incidentpilot-api` | No |
| `VERIFICATION_TICKS` | No | `4` | Samples to wait before recovery verification | `incidentpilot-api` | No |
| `PHYSICAL_SIM_ENABLED` | No | `true` (set `false` in prod) | Simulated rack/humidity/vibration demo collector | `incidentpilot-api` | No |

### C. Frontend Build Variables
| Variable | Required | Purpose | Where to Obtain | Service | Secret |
|---|---|---|---|---|---|
| `VITE_API_URL` | Yes | Public origin/host of FastAPI backend | `incidentpilot-api` Render URL | `incidentpilot-web` | No |
| `VITE_SHOW_PHYSICAL` | No | Forces Physical Operations nav visibility when `"true"` | Set `false` unless using Cyberwave | `incidentpilot-web` | No |

### D. Database Variables
- `DATABASE_URL` (**Secret**, Required in prod): Render Postgres `postgres://...` is automatically converted to `postgresql+psycopg://...` by `Settings._psycopg_driver` in `backend/app/core/config.py`.

### E. Redis Variables
- `REDIS_URL` (**Secret**, Optional): Connection URL for Render Key Value / Redis (`redis://...`). If omitted, the backend falls back to in-memory cache (`memory_fallback` in `/api/health`).

### F. AI & Research API Credentials
| Variable | Required | Purpose | Where to Obtain | Service | Secret |
|---|---|---|---|---|---|
| `ANTHROPIC_API_KEY` (alias `LLM_API_KEY`) | Recommended | Anthropic Claude narrative RCA & reasoning (falls back to deterministic report if unset) | Anthropic Console (`console.anthropic.com`) | `incidentpilot-api` | **Yes** |
| `LLM_MODEL` | No | Claude model ID (default `claude-sonnet-4-20250514`) | Anthropic model docs | `incidentpilot-api` | No |
| `LLM_TIMEOUT_SECONDS` | No | Claude request timeout (default `45.0`) | Config | `incidentpilot-api` | No |
| `OLOSTEP_API_KEY` | Recommended | Live external documentation research during RCA | Olostep Dashboard (`olostep.com`) | `incidentpilot-api` | **Yes** |
| `OLOSTEP_BASE_URL` | No | Olostep API base (`https://api.olostep.com/v1`) | Olostep docs | `incidentpilot-api` | No |
| `OLOSTEP_RESEARCH_ENABLED` | No | Enable/disable Olostep step in LangGraph (`true`) | Config | `incidentpilot-api` | No |
| `OLOSTEP_TIMEOUT_SECONDS` | No | Olostep HTTP timeout (`60.0`) | Config | `incidentpilot-api` | No |
| `OLOSTEP_MAX_RETRIES` | No | Olostep retry count (`3`) | Config | `incidentpilot-api` | No |

### G. Security & Authentication Variables
- `JWT_SECRET` (**Secret**, Required): Must be a strong random string (≥32 bytes) in production.
- `JWT_ACCESS_MINUTES` (Optional, default `60`): Access token TTL in minutes.
- `JWT_REFRESH_DAYS` (Optional, default `7`): Refresh token TTL in days.
- `AUTH_REQUIRED` (Required `true` in prod): Rejects unauthenticated API requests.
- `APP_API_KEY` (**Secret**, Optional): Shared `X-API-Key` guard for operator mutation endpoints.
- `INGESTION_RATE_LIMIT_PER_MIN` (Optional, default `120`): Per-token ingestion rate limit.

### H. Optional Integration Credentials
- **Cyberwave (Physical Operations):** `CYBERWAVE_API_KEY` (**Secret**), `CYBERWAVE_BASE_URL`, `CYBERWAVE_WORKSPACE_ID`, `CYBERWAVE_ENVIRONMENT_ID`, `CYBERWAVE_ROBOT_REGISTRY_ID`, `CYBERWAVE_CAMERA_REGISTRY_ID`, `CYBERWAVE_CONTROL_MODE`, `CYBERWAVE_ALLOW_BILLABLE_SIMULATION`, `CYBERWAVE_ALLOW_LIVE_HARDWARE`, `CYBERWAVE_A2A_ENABLED`, `CYBERWAVE_MAX_MOVE_M`, `CYBERWAVE_MISSION_TIMEOUT_S`.
- **Observability:** `LOKI_URL`, `OTEL_EXPORTER_OTLP_ENDPOINT`.

---

## 2. Credential Acquisition Checklist

| Credential | Source | Generated By |
|---|---|---|
| `ANTHROPIC_API_KEY` | Anthropic Console (`console.anthropic.com`) | External (Manual) |
| `OLOSTEP_API_KEY` | Olostep Dashboard (`olostep.com`) | External (Manual) |
| `CYBERWAVE_API_KEY` | Cyberwave Dashboard (`cyberwave.com`) — only if using Physical Ops | External (Optional) |
| `DATABASE_URL` | Render PostgreSQL (`incidentpilot-db` → `connectionString`) | **Render** |
| `REDIS_URL` | Render Key Value / Redis (`connectionString`, optional) | **Render** (optional) |
| `JWT_SECRET` | Render `generateValue: true` or `openssl rand -hex 32` | **Render / Local CLI** |
| `APP_API_KEY` | Render `generateValue: true` or `openssl rand -hex 24` | **Render / Local CLI** |

---

## 3. Render Service Configuration Summary

- **Backend (`incidentpilot-api`):**
  - Root Directory: `backend`
  - Build Command: `pip install -r requirements.txt`
  - Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
  - Health Check Path: `/api/health`
  - Database Init: `app/main.py` lifespan calls `init_db()` (`Base.metadata.create_all` + `_ensure_tenant_columns()`). Note: `alembic` is not currently listed in `backend/requirements.txt` (see blockers below).
- **Frontend (`incidentpilot-web`):**
  - Type: Static Site (`runtime: static`)
  - Root Directory: `frontend`
  - Build Command: `npm ci && npm run build`
  - Publish Directory: `dist`
  - Rewrite Rule: `/*` → `/index.html`

---

## 4. Remaining Blockers Before Production Deployment
1. **Unpushed local commits:** Local auth, SaaS onboarding, redesigned UI, and `render.yaml` updates are not yet pushed to `https://github.com/sreechakra180/incidentpilot-ai`.
2. **Alembic not in `backend/requirements.txt`:** `backend/alembic.ini` and `backend/alembic/` exist, but `alembic` is missing from `backend/requirements.txt`. Add `alembic` to `requirements.txt` if you want to run `alembic upgrade head` in Render's build/pre-deploy step (otherwise `init_db()` creates tables via `SQLAlchemy` `create_all`).
3. **Production flags in `render.yaml`:** `render.yaml` sets `ENVIRONMENT=production` and `AUTH_REQUIRED="true"`, but does not explicitly set `DEMO_MODE="false"` or `PHYSICAL_SIM_ENABLED="false"` (which default to `true` in `config.py`). Set both in `.env.render.backend.example` / Render Environment.
