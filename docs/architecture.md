# IncidentPilot AI — Architecture

Problem statement **B3 – The AI On-Call Engineer** (Homingo Hack Days – Edition 01).

## 1. High-level flow

```
 ┌──────────────┐   samples    ┌───────────────┐  anomalies  ┌──────────────────┐
 │ Telemetry    │────────────▶ │ ML detection  │───────────▶ │ Incident service │
 │ • simulated  │  (every tick)│ IsolationForest│            │ (dedupe, severity)│
 │ • real host  │              │ + z-score      │            └────────┬─────────┘
 └──────────────┘              └───────────────┘                     │ new incident
                                                                     ▼
 ┌──────────────────────────── LangGraph pipeline ─────────────────────────────┐
 │ monitoring → investigation → root_cause → olostep_research → security →    │
 │ correlation → remediation  ──▶ status = awaiting_approval                  │
 └─────────────────────────────────────────────────────────────────────────────┘
                                                                     │
                     human approves an allow-listed action (UI / API)│
                                                                     ▼
            remediation_service.execute ──▶ verification agent ──▶ resolved / still failing
```

Every step writes to PostgreSQL (incidents, evidence, research, actions, approvals,
verifications, audit log), so the UI only renders what the backend actually recorded.

## 2. Components

| Layer | Location | Responsibility |
|---|---|---|
| Telemetry | `backend/app/monitoring/` | `simulator.py` generates clearly-labelled **simulated** telemetry + logs for 5 demo services and supports fault injection. `metrics_collector.py` also collects **real** host metrics (psutil) and real request latency/error rate for the backend itself. |
| ML | `backend/app/ml/` | preprocessing (median imputation, scaling), feature engineering (time features), detectors (`IsolationForestDetector`, `ZScoreDetector`) behind a common `BaseDetector` interface, evaluation on labelled data. |
| Agents | `backend/app/agents/` | LangGraph `StateGraph` with typed state. Agents: monitoring, investigation, root cause, Olostep research, security, correlation, remediation, verification. |
| Olostep | `backend/app/integrations/olostep/` | REST client (Bearer auth, timeouts, retries with backoff on 429/5xx, error mapping) + Scrapes, Searches, Answers, Retrieve, Crawls, Maps wrappers. |
| Services | `backend/app/services/` | incident lifecycle, analysis (runs graph), remediation (allow-list, approval, execution), recovery verification, audit, background monitoring loop. |
| API | `backend/app/api/routes/` | FastAPI routers; Pydantic schemas in `app/schemas`. |
| Frontend | `frontend/` | React + TS + Vite + Tailwind + Recharts dashboard (8 pages). Talks only to the backend; never sees the Olostep key. |
| Observability | `infrastructure/` | Prometheus scrapes `/metrics`, Grafana dashboards, Loki receives backend logs via HTTP push, OpenTelemetry spans for API + agent steps. |

## 3. Evidence taxonomy (anti-hallucination contract)

Each `EvidenceRecord` has a `classification`:

* `confirmed_evidence` — a log line or metric sample that exists in the database (with id/timestamp).
* `hypothesis` — a candidate root cause, which must reference confirmed evidence ids.
* `external_documentation` — content retrieved through Olostep, with its source URL.
* `recommended_action` — an allow-listed remediation proposal.

The root-cause agent only builds hypotheses from signatures that matched stored evidence.
If an LLM is configured, its output is validated: hypotheses citing evidence ids that do not
exist are discarded. External documentation is correlated per hypothesis with an explicit
`supports` / `does_not_support` / `inconclusive` verdict and the statement that public docs
describe a general mechanism, not proof of the internal failure.

## 4. Safety model for remediation

* Only actions in `ACTION_CATALOG` (`remediation_service.py`) can exist; parameters are validated.
* No shell commands are ever executed; LLM text is never executed.
* Every action requires an explicit human approval record before execution.
* Actions only affect **demo (simulated) services**; the real backend is never modified.
* Every proposal, approval, rejection, execution and verification is written to `audit_logs`.

## 5. Real vs simulated

| Item | Real | Simulated |
|---|---|---|
| Backend host CPU/memory/disk/network (`incidentpilot-backend`) | ✅ psutil | |
| Backend API latency / error rate | ✅ measured by middleware | |
| Demo services (api-gateway, orders, payments, postgres-primary, redis-cache) | | ✅ labelled `is_simulated` |
| Fault scenarios & their logs | | ✅ injected via `/api/simulation` |
| Anomaly detection, incident creation, agents, DB persistence | ✅ | |
| Olostep search / scrape / answers | ✅ live API when key configured | |
| Remediation execution | | ✅ acts on simulator state only |
