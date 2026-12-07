# IncidentPilot AI — Production & Render Release Checklist

**Status:** **CODE & CONFIG READY FOR RENDER DEPLOYMENT; EXTERNAL CREDENTIALS & LIVE POSTGRES RUN PENDING** (see Section 2).

---

## 1. Completed & Verified Items

| # | Area | Status | Evidence / Notes |
|---|------|--------|------------------|
| 1 | **Service Multi-Tenant Scoping** | Fixed & Verified | Scoped `Service` uniqueness to `(project_id, name)` via `ix_service_project_name` in `backend/app/database/models.py` and Alembic migration `73fb86fcfcb7`. Tested two organizations enrolling `local-app` simultaneously in `pytest`. |
| 2 | **Refresh-Token Rotation & Revocation** | Fixed & Verified | Added `RefreshToken` table (`jti`, `family_id`, `revoked_at`, `replaced_by_jti`), implemented rotation + replay family revocation in `auth.py` `/refresh`, and token invalidation on `/logout`. Updated `frontend/src/services/api.ts`, `AppLayout.tsx`, and `Settings.tsx`. |
| 3 | **Automated Backend `pytest` Suite** | Passed (`5/5`) | Added `backend/tests/conftest.py`, `test_auth_and_isolation.py`, and `test_lifecycle_and_security.py`. Verified registration, email verification, login, refresh rotation/replay protection, logout revocation, org/project/service isolation, agent enrollment/revocation, telemetry ingest, anomaly detection, deterministic investigation, human approval, recovery verification, and SSRF protection. |
| 4 | **Anthropic & Olostep Graceful Degradation** | Verified | `llm_model="claude-sonnet-4-20250514"`, standard `client.messages.create(...)`, and deterministic fallback (`llm_used=False`) verified in `pytest` without fabricating LLM output. |
| 5 | **Production Config & Security** | Verified | `ENVIRONMENT=production`, `DEMO_MODE=false`, `AUTH_REQUIRED=true`, strong `JWT_SECRET` (`generateValue: true` on Render), rate limiting on `/auth/*` and `/ingest/*`, safe error handlers without stack traces, and `frontend_url` normalization in `config.py`. |
| 6 | **PostgreSQL & Alembic Migrations** | Prepared & Validated | `config.py` converts `postgres://` / `postgresql://` -> `postgresql+psycopg://`. `init_db()` skips `create_all()` / `_ensure_columns()` when `ENVIRONMENT=production`. `alembic upgrade head` (`41c7c39577f2` -> `73fb86fcfcb7`) validated on clean DB. `render.yaml` runs `alembic upgrade head` via `preDeployCommand`. |
| 7 | **Redis & TLS Support** | Hardened | `backend/app/services/cache.py` supports `redis://` and `rediss://` with `retry_on_timeout=True`, `health_check_interval=30`, reconnect on `status()`, and in-memory fallback. |
| 8 | **Render Blueprint (`render.yaml`)** | Updated | Configured `incidentpilot-db` (PostgreSQL), `incidentpilot-redis` (Key Value, `ipAllowList: []`), `incidentpilot-api` (Python web service with `preDeployCommand: alembic upgrade head` and `/api/health`), and `incidentpilot-web` (Static Site with `/* -> /index.html` SPA rewrite and `VITE_API_URL`). |
| 9 | **Frontend Connectivity & Build** | Passed | Removed hardcoded `http://localhost:8000` snippet in `Integrations.tsx` (`API_ORIGIN \|\| window.location.origin`). `npm run lint` (`0` errors) and `npm run build` passed. |
| 10 | **Agent Clean-Venv Install** | Passed | `incidentpilot_agent-0.1.0-py3-none-any.whl` installed cleanly in an isolated venv; `incidentpilot --version` -> `incidentpilot-agent 0.1.0`. |

---

## 2. Remaining External Setup Requirements (Before Going Live)

1. **Anthropic API Billing Credits:** Fund the Anthropic account for `ANTHROPIC_API_KEY` (current local dev key returned `400 credit balance too low`; deterministic fallback works in the meantime).
2. **Olostep API Credits:** Top up `OLOSTEP_API_KEY` if live external doc search is desired (free tier reached `402`).
3. **Production SMTP Credentials:** Supply `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, and `SMTP_FROM` in the Render dashboard and verify live email delivery.
4. **Live PostgreSQL Migration Run:** On first Render deploy, confirm `preDeployCommand: alembic upgrade head` completes cleanly against the managed Render PostgreSQL instance.
5. **Custom Domain / CORS Exact Origin:** Set `CORS_ORIGINS` in the Render dashboard if using a custom frontend domain outside `*.onrender.com`.
6. **PyPI Publication (Optional):** Configure PyPI Trusted Publishing for `.github/workflows/publish-agent.yml` and push a release tag if distributing `incidentpilot-agent` via public PyPI.
