# IncidentPilot AI

**Autonomous AI SRE and intelligent incident response platform.**
Homingo Hack Days Edition 01, Problem B3: *The AI On-Call Engineer.*

IncidentPilot watches service telemetry, detects anomalies with machine learning, opens incidents, and runs a team of
LangGraph agents that investigate the cause, research public documentation with Olostep, and propose safe fixes.
A human approves every fix. After a fix runs, the system checks that the service actually recovered.
A physical-infrastructure module adds data-centre sensors and Cyberwave digital twins: a Unitree Go2 twin can be sent,
with approval, to inspect an overheating rack.

---

## Contents

1. [What it does](#1-what-it-does)
2. [The problem](#2-the-problem)
3. [Features](#3-features)
4. [Architecture](#4-architecture)
5. [Tech stack](#5-tech-stack)
6. [Project structure](#6-project-structure)
7. [Getting started](#7-getting-started)
8. [Configuration](#8-configuration)
9. [Demo walkthrough](#9-demo-walkthrough)
10. [AI agents](#10-ai-agents)
11. [Anomaly detection](#11-anomaly-detection)
12. [Olostep integration](#12-olostep-integration)
13. [Cyberwave Physical AI Integration](#13-cyberwave-physical-ai-integration)
14. [Safety and security](#14-safety-and-security)
15. [API reference](#15-api-reference)
16. [Testing](#16-testing)
17. [Observability](#17-observability)
18. [Real vs simulated data](#18-real-vs-simulated-data)
19. [Development progress and known limitations](#19-development-progress-and-known-limitations)

---

## 1. What it does

```
telemetry ─► anomaly model ─► incident ─► investigation agents ─► report + proposed actions
                                              │                              │
                                   Olostep web research              human approves
                                   Cyberwave robot inspection               │
                                                                    allow-listed action runs
                                                                            │
                                                                 recovery verified or not
```

- **Connects** to Kubernetes, Loki, Elasticsearch/OpenSearch and Prometheus, or receives pushed telemetry.
- **Detects** abnormal behaviour per service with an Isolation Forest + z-score ensemble.
- **Investigates** with seven agents that cite only evidence stored in the database.
- **Researches** each hypothesis on the public web through Olostep (search, scrape, answers).
- **Proposes** fixes from a fixed allow-list, each with risk level and expected impact.
- **Waits** for a named human to approve, then executes against the simulated environment.
- **Verifies** recovery by re-scoring fresh telemetry against the baseline.
- **Inspects** physical racks with a Cyberwave Go2 twin when a temperature incident opens.

## 2. The problem

On-call engineers lose the first 20 to 40 minutes of an incident collecting the same context every time:
dashboards, logs, recent deployments, config, and a search for the error message.
IncidentPilot does that collection automatically and keeps the human in charge of every change.

## 3. Features

| Area | What is implemented |
|---|---|
| Connectors | Kubernetes, Grafana Loki, Elasticsearch/OpenSearch and Prometheus, polled read-only with encrypted credentials |
| Monitoring | Connected real services, 5 simulated demo microservices, and the backend's real host (psutil) |
| Fault injection | DB pool exhaustion, memory leak, CPU saturation, bad deployment, rack overheating |
| ML detection | Per-service Isolation Forest + z-score; model registry with joblib persistence |
| Incidents | Auto-open after 3 anomalous samples in 5; correlation with dependent services |
| Investigation | LangGraph pipeline of 7 agents (+ physical agent for facility incidents) |
| Root cause | Measured metric shifts, new log messages, releases and Kubernetes state, ranked over the dependency graph |
| Evaluation | 250 injected faults in real recorded Kubernetes telemetry (RCAEval), plus the synthetic set |
| Research | Olostep search → scrape → answers, credibility ranking, Redis/in-memory cache |
| Remediation | Allow-listed actions, parameter validation, approval records, audit log |
| Verification | Before/after anomaly rate and per-metric checks against baseline + 3σ |
| Physical | 6 racks + 2 CRAC units (simulated sensors), physical anomalies and incidents |
| Cyberwave | Auth check, own-workspace discovery, approval-gated Go2 inspection missions |
| Dashboard | Operations, model evaluation, workspace and physical-operations pages |

## 4. Architecture

```
┌──────────────┐  /api (proxy)  ┌─────────────────────────── FastAPI backend ───────────────────────────┐
│ React + Vite │ ─────────────► │ routes ─► services ─► LangGraph agents ─► integrations (Olostep,       │
│  dashboard   │                │              │                              Cyberwave, LLM)           │
└──────────────┘                │   monitoring engine (5 s tick)                                        │
                                │     ├─ telemetry simulator + psutil host collector                     │
                                │     ├─ connectors ◄─ Kubernetes, Loki, Elasticsearch, Prometheus       │
                                │     ├─ ML model registry ─► anomalies ─► incidents                     │
                                │     └─ physical collector (racks, CRAC) ─► physical incidents          │
                                └──────┬───────────────┬──────────────────────┬─────────────────────────┘
                                       │               │                      │
                                 PostgreSQL/SQLite   Redis (optional)   /metrics → Prometheus
```

## 5. Tech stack

- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS 4, Recharts, React Router, Axios, Lucide
- **Backend:** Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2, PostgreSQL (SQLite for local runs), Redis (optional)
- **AI / ML:** LangGraph, scikit-learn (Isolation Forest), optional Anthropic Claude for report writing
- **Integrations:** Kubernetes, Loki, Elasticsearch/OpenSearch and Prometheus HTTP APIs, Olostep REST API, Cyberwave Python SDK 0.7.6 + A2A JSON-RPC
- **Observability:** Prometheus client, Loki log push, OpenTelemetry (FastAPI instrumentation, OTLP export)

## 6. Project structure

```
backend/
  app/
    api/routes/        monitoring, incidents, olostep, ml, cyberwave, physical
    agents/            detection, investigation, physical, rca, research, security, remediation, verification, orchestrator
    core/              config, logging (secret redaction), security, tracing, TLS trust store
    database/          SQLAlchemy models and session
    integrations/      kubernetes, loki, elasticsearch, prometheus (shared client: connector.py)
      olostep/         client, scrape, search, answers, retrieve, crawls, maps
      cyberwave/       client, twin_manager, telemetry, simulation, inspection, camera, a2a, schemas
    ml/                feature engineering, preprocessing, anomaly detection, root-cause ranking, evaluation, real-data benchmark
    monitoring/        simulators, metrics/log collectors, health checks
    services/          monitoring engine, incidents, remediation, recovery, connectors, physical collector
    schemas/           request models
    tests/             pytest suite (mocked external services)
  requirements.txt
frontend/
  src/                 components, pages (incl. pages/physical), layouts, hooks, services, context, types, utils
infrastructure/        k8s-lab: throwaway Kubernetes cluster with real failures
.env.example
```

## 7. Getting started

### Prerequisites

- Python 3.11+
- Node.js 20+ (tested with 24)
- Optional: PostgreSQL 16 and Redis 7 (SQLite and an in-memory cache are used otherwise)

### Backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
copy ..\.env.example .env      # then add your keys to backend\.env
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

API docs: http://localhost:8000/docs. Prometheus metrics: http://localhost:8000/metrics.

On first start the backend creates the database, trains the baseline models (a few seconds) and starts the
monitoring loop.

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The dev server proxies `/api` to `http://localhost:8000`
(override with `BACKEND_URL` in `frontend/.env`).

> **Networks with TLS inspection:** outbound HTTPS from the backend uses the operating-system trust store
> (`truststore`), so corporate proxies or antivirus HTTPS scanning work without disabling certificate checks.
> If `npm install` fails with a certificate error, run it with `NODE_OPTIONS=--use-system-ca`.

### Docker Compose

*In progress:* `docker-compose.yml` (frontend, backend, PostgreSQL, Redis, Prometheus, Grafana, Loki) is not
committed yet. See [section 19](#19-development-progress-and-known-limitations).

## 8. Configuration

All settings are environment variables, read from `backend/.env` (then a root `.env`).
[.env.example](.env.example) lists every option with its default.

| Variable | Purpose |
|---|---|
| `OLOSTEP_API_KEY` | Olostep research. Without it, research is skipped and recorded as skipped. |
| `CYBERWAVE_API_KEY` | Cyberwave twins and inspections. Without it, missions are created as `blocked` with the reason. |
| `LLM_API_KEY` / `ANTHROPIC_API_KEY` | Optional LLM report writer. Without it, reports are deterministic. |
| `APP_API_KEY` | Optional operator secret for approve / inject / plan endpoints (`X-API-Key` header). |
| `JWT_SECRET` | Signs sessions and derives the key that encrypts connector credentials. Changing it means entering those again. |
| `ALLOW_PRIVATE_INTEGRATION_URLS` | Default `false`. `true` lets connectors reach private addresses; only for a self-hosted, single-tenant install. |
| `DATABASE_URL`, `REDIS_URL` | Storage. Defaults: SQLite file, in-memory cache. |
| `CYBERWAVE_CONTROL_MODE` | `preview` (free kinematic runtime, default) or `simulation` (billable MuJoCo). |
| `CYBERWAVE_ALLOW_BILLABLE_SIMULATION` | Must be `true` before `simulation` mode is accepted. |
| `RACK_TEMP_MIN_C`, `RACK_TEMP_MAX_C` | Demo rack temperature range (20–25 °C), not a universal standard. |

Each integration has its own credential. Keys are read only by the backend, are never returned by any API
response, and are redacted from logs.

## 9. Demo walkthrough

**Software incident (about 2 minutes)**

1. Open **Overview**. All services are healthy.
2. In *Demo fault injection*, choose **Database connection pool exhaustion** and select **Inject fault**.
   This also simulates a deployment of `orders-service` 2.4.1.
3. Within ~30 s the anomaly model flags `orders-service`, and an incident strip appears.
4. Open it in **AI investigation**: the agent timeline fills in, then the report names the pool exhaustion after
   release 2.4.1 and cites evidence IDs (logs, metrics, deployment, pool config).
5. **External documentation** shows SQLAlchemy / PostgreSQL pages found by Olostep, each marked as
   *supports*, *inconclusive* or *does not support*. They are context, not proof.
6. Under **Recommended actions**, approve *Roll back orders-service*. It executes, then
   **Recovery verification** re-scores new samples. The incident resolves only if every check passes.

**Physical incident (Cyberwave)**

1. Open **Physical infrastructure**, inject **Server Rack 04 overheating**.
2. Rack 04 climbs toward 38 °C (expected 20–25 °C), CRAC-02 vibration rises, and `payments-service` on that rack
   starts logging CPU thermal throttling.
3. A *Physical infrastructure anomaly* incident opens. **Physical investigation** shows the affected racks, the
   software they host and the related `payments-service` incident.
4. The physical agent prepares an inspection mission. In **Robot inspection**, review the Cyberwave plan and
   approve it. The Go2 twin walks to the rack in preview mode; the mission records its position before and after
   and a camera frame if a camera twin exists. All of it is labelled *simulated observation*.
5. Select **Restore cooling**. Temperatures return to range.

## 10. AI agents

The investigation graph (LangGraph `StateGraph`):

```
monitoring → investigation → [physical investigation] → root cause → Olostep research
           → security → correlation report → remediation proposals → END (waits for a human)
```

| Agent | Job |
|---|---|
| Monitoring | Aggregates stored ML anomaly records; defines the services in scope |
| Investigation | Metrics before vs after the incident began, log messages that are new or surging, deployments in the last 2 h, Kubernetes state, configs |
| Physical investigation | Rack and cooling telemetry, hosted services, prepares (never dispatches) inspection missions |
| Root cause | Ranks services by how strongly they changed, discounting symptoms a changed dependency explains; each hypothesis lists the evidence IDs it rests on |
| Olostep research | Searches, reads and asks about the top hypotheses; ranks sources by credibility |
| Security | Flags security-relevant log signals and external advisories |
| Remediation | Maps hypotheses to allow-listed actions; never executes |
| Verification | Runs after an approved action and decides whether the service recovered |

Findings are kept in four separate classes: **confirmed evidence**, **hypotheses**, **external documentation** and
**recommended actions**. Agents never invent logs, metrics or results: a hypothesis may cite only evidence records
that exist in the database (a test enforces this). If an LLM key is set, the LLM rewrites the summary from the
same structured evidence, and its output is schema-validated.

**How the root cause is found.** There is no library of known failures. For every service in the incident's dependency
neighbourhood the agents measure, against that service's own earlier behaviour:

1. **Metric shift:** change of the median after the incident began, in units of the metric's normal spread.
2. **Log novelty:** messages with their variable parts masked, marked *new*, *surging* or *ongoing*.
3. **Releases** shortly before the first change.
4. **Kubernetes state:** OOM kills, crash loops, image and configuration errors, unschedulable pods.

Latency, errors and traffic propagate from callee to caller, so they count for less when a dependency also changed.
A failure nobody has described still gets ranked, because the ranking never looks at what the failure is called.
Confidence is a heuristic score that drops when a second service looks similar; it is not a probability.

### Connectors

Add them under **Integrations**. Each is polled at its own interval (10 s or more) and only ever reads.

| Connector | Reads | Becomes |
|---|---|---|
| Kubernetes | Deployments, StatefulSets, ReplicaSets, pods, Warning events, pod metrics (if metrics-server runs) | Services and dependencies, CPU and memory as % of limit, logs, releases, incidents for unhealthy workloads |
| Grafana Loki | Warning and error lines (LogQL) | Logs per service |
| Elasticsearch / OpenSearch | Warning and error documents (`_search`) | Logs per service |
| Prometheus | One PromQL query per metric | Metrics for one service |

- Dependencies come from environment variables that name another workload (`http://cart:8080`); values are not stored.
- The Kubernetes role needs only `get` and `list`, and no access to Secrets or ConfigMaps:
  see the `Role` in [infrastructure/k8s-lab/shop.yaml](infrastructure/k8s-lab/shop.yaml).
- Kubernetes problems are never fixed automatically. The proposed action is advice, and verification re-reads the cluster.
- [infrastructure/k8s-lab](infrastructure/k8s-lab/README.md) starts a small cluster with real failures to try this on.

## 11. Anomaly detection

- **Features:** CPU, memory, disk, network, latency, error rate, DB connections, plus time-of-day encoding.
- **Models:** one per service. Isolation Forest (threshold: 99.5th percentile of training scores plus a margin)
  combined with a z-score detector (|z| > 6). Time of day is used only once a full day of history exists.
- **Training:** simulated services train on 24 h of simulated normal telemetry. The real host trains on its own
  history after 60 samples, connected services after 30.
- **Physical sensors:** per-asset Isolation Forest plus configurable expected-range rules.

### Evaluation

**On real telemetry.** [RCAEval RE1](https://zenodo.org/records/14590730) (CC-BY-4.0) holds telemetry recorded from two
microservice systems on Kubernetes, with 125 labelled faults each. Constants were tuned on Online Boutique only.
Sock Shop was held out and scored once, with the finished method.

| | Sock Shop (held out) | Online Boutique (tuned on) |
|---|---|---|
| Faulty service ranked first | **94.4%** | 86.4% |
| Faulty service in the top three | 94.4% | 92.8% |
| Baseline, largest metric change: first / top three | 84.8% / 99.2% | 72.0% / 93.6% |
| Faults detected, median delay | 100%, 25 s | 99.2%, 27.5 s |
| Healthy 10-minute periods with a false alarm | 4.8% | 16.8% |

CPU, memory, disk and delay faults were ranked first every time. Packet loss is the weak spot: 72% and 40%.
On top-three accuracy the simple baseline is better, because this method commits harder to its first choice.

*What this does not show:* the faults were injected, not organic outages, and RE1 contains no logs, releases or
Kubernetes state, so those parts of the analysis are covered by tests and the lab but have no accuracy figure.

Reproduce it from `backend/` (110 MB download, about 10 minutes):

```powershell
.venv\Scripts\python.exe -m app.ml.benchmark --download
```

**On synthetic data.** 950 normal and 50 fault samples per simulated service, reported separately as such.
Both are on the **Model evaluation** page and at `GET /api/ml/evaluation`.

## 12. Olostep integration

Base URL `https://api.olostep.com/v1`, Bearer authentication, key held server-side.

| Endpoint | Used for |
|---|---|
| `POST /searches` | Find documentation for a hypothesis (official domains first, then open web) |
| `POST /scrapes` | Read the top pages as markdown; `size_exceeded` content is fetched from hosted URLs |
| `POST /answers` | Structured question about the cause and fix; `NOT_FOUND` is treated as a valid answer |
| `POST /crawls`, `GET /crawls/{id}/pages`, `GET /retrieve` | Async crawl → poll → paginate (integer cursor) → retrieve |
| `POST /maps` | Discover URLs on a documentation site |

Retries cover 429, 5xx and network errors (respecting `Retry-After`). 401/402/403 errors fail fast. Every call,
including skipped and failed ones, is stored in research history with latency and credits.

## 13. Cyberwave Physical AI Integration

Scenario: data centre DC1, Server Rack 04 overheats because CRAC-02 loses airflow. A Unitree Go2 twin with a
standard camera inspects it.

**Modules** (`backend/app/integrations/cyberwave/`):

| File | Responsibility |
|---|---|
| `client.py` | SDK wrapper: lazy client, error classification (auth / unavailable / safety), timing logs |
| `twin_manager.py` | Discover workspaces → environments → twins; select targets; provision missing twins on request |
| `telemetry.py` | Twin position/rotation and sensor status; fields Cyberwave does not report stay empty |
| `simulation.py` | Mode policy (`preview` / `simulation`), readiness checks, usage and credit estimate |
| `inspection.py` | Mission plan → human approval → one dispatch → wait → measure → evidence |
| `camera.py` | Latest camera frame from the camera twin, stored locally |
| `a2a.py` | A2A JSON-RPC (`message/stream` SSE, `tasks/get`, `tasks/cancel`), off by default |

**Mission lifecycle:** `planned → awaiting_approval → approved → dispatching → running → completed / failed`,
or `blocked` (with the reason and setup instructions), `rejected`, `cancelled`.

**Rules the code enforces:**

- Only environments in **your own workspace** are used. `environments.list()` also returns other users'
  public environments; those are shown for reference only and never receive a plan, command or new twin.
- Live hardware mode is refused in code. Billable MuJoCo simulation needs an explicit flag.
- Instructions come from a fixed template ("walk forward N m toward the rack, then stop"), with N ≤ 2 m. No
  free-text or LLM-written robot commands.
- At most one of the actions Cyberwave offers is dispatched, and only after a named human approves.
- A successful API response is not treated as movement. Motion counts as verified only if the twin's measured
  position changed by at least 0.1 m.
- Every robot, twin and camera observation is labelled `simulated_observation`. Nothing is presented as a
  real-world reading.
- Camera frames and external documents are evidence for the investigation, never proof of a root cause.

**Status with the configured key** (verified 6 Dec 2026): authentication succeeds and discovery runs (read-only).
The two environments in the user's workspace (`HOMINGO`, `Default Environment`) contain no Go2 twin yet, so
missions are correctly `blocked` with setup instructions. To enable inspections, add a Go2 and camera twin in the
Cyberwave dashboard, or use **Add Go2 and camera twins** on the Cyberwave overview page (asks for confirmation).
No robot command has been dispatched to the real platform yet.

## 14. Safety and security

- Credentials live only in `backend/.env` (git-ignored) and are never sent to the browser or returned by the API.
- Logs redact bearer tokens and known key formats.
- Remediation: allow-list, parameter validation, simulated-workload targets only, approval record required at
  execution time, full audit log. No shell commands exist; LLM output is never executed.
- Optional `APP_API_KEY` guards every mutating endpoint.
- TLS verification is always on (OS trust store, or the CA certificate given for a connector).
- Connector credentials are encrypted at rest (Fernet) and never returned by the API.
- Connector URLs may not point at private, loopback or cloud-metadata addresses, and redirects are not followed.
  `ALLOW_PRIVATE_INTEGRATION_URLS=true` allows private networks; metadata addresses stay blocked.
- Real and simulated data never mix: a connector skips a workload whose name belongs to a simulated service.

## 15. API reference

Interactive docs at `/docs`. Main routes:

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Dependencies and monitoring-loop status |
| GET | `/api/dashboard/overview` | Counts, MTTR, anomaly timeline, data sources |
| GET | `/api/services`, `/api/services/{name}` | Services with latest metrics and model |
| GET | `/api/metrics?service=&minutes=` | Time series with anomaly flags |
| GET | `/api/logs`, `/api/events`, `/api/audit` | Logs, recent warnings/errors, audit trail |
| GET | `/api/incidents`, `/api/incidents/{id}` | Incidents; detail includes evidence, report, actions |
| POST | `/api/incidents/{id}/investigate` | Re-run the investigation graph |
| GET/POST | `/api/incidents/{id}/research` | Research history / research a hypothesis |
| GET/POST | `/api/incidents/{id}/remediation` | Proposed actions / propose an allow-listed action |
| POST | `/api/incidents/{id}/approve` | Approve or reject an action (runs it if approved) |
| GET/POST | `/api/incidents/{id}/verify` | Verification results / run verification |
| GET | `/api/remediation/catalog`, `/api/remediation/actions`, `/api/verifications` | Catalog and history |
| GET | `/api/olostep/status`, `/api/olostep/research` | Connection and call history |
| POST | `/api/olostep/search`, `/scrape`, `/answer`, `/map`, `/crawl` | Direct Olostep calls |
| POST/GET | `/api/ml/anomaly-detection`, `/api/ml/status`, `/api/ml/train`, `/api/ml/evaluation`, `/api/ml/anomalies` | ML |
| GET/POST | `/api/projects/{id}/integrations` | List / add connectors |
| POST/DELETE | `/api/projects/{id}/integrations/{id}/test`, `/api/projects/{id}/integrations/{id}` | Read now / remove |
| GET | `/api/cyberwave/status`, `/environments`, `/twins`, `/telemetry` | Cyberwave state |
| POST | `/api/cyberwave/inspection/plan`, `/inspection/approve` | Plan / approve a mission |
| GET | `/api/cyberwave/inspection`, `/inspection/{id}`, `/inspection/{id}/evidence` | Missions and evidence |
| POST | `/api/cyberwave/inspection/{id}/cancel`, `/api/cyberwave/twins/provision` | Cancel / create missing twins |
| GET | `/api/physical/assets`, `/telemetry`, `/anomalies`, `/incidents` | Physical infrastructure |
| POST | `/api/simulation/inject`, `/api/simulation/clear`, `/api/physical/cooling/restore` | Demo controls |

Errors use one shape: `{"error": {"code": "...", "message": "..."}}`.

## 16. Testing

```powershell
cd backend
.venv\Scripts\python.exe -m pytest -q
```

Connector APIs are mocked with `httpx.MockTransport`; the tests need no network and use a temporary database.
For the connectors against a live cluster, see [infrastructure/k8s-lab](infrastructure/k8s-lab/README.md).

**Latest results (21 Dec 2026):**

| Suite | Result |
|---|---|
| Backend | 38 passed: auth and tenant isolation, incident lifecycle, root cause, connectors, credential and SSRF safety |
| Live lab (k3s + Loki) | Out-of-memory release and missing image both traced to the faulty workload; recovery verified after rollback |
| Frontend | `tsc` clean, ESLint 0 errors (3 fast-refresh warnings), `vite build` succeeds |

The suite does not cover the Olostep and Cyberwave clients.

**Not yet tested against the real Cyberwave platform** (needs a Go2 twin in your workspace, and credits for `simulation`
mode): control-agent planning, dispatch, `actions.wait`, camera frames, A2A tasks.

## 17. Observability

- `GET /metrics`: Prometheus metrics (`incidentpilot_service_metric`, anomaly/incident/remediation counters,
  Olostep call counter, HTTP latency histogram).
- Structured JSON logs; set `LOKI_URL` to push them to Loki.
- OpenTelemetry spans per request and per agent; set `OTEL_EXPORTER_OTLP_ENDPOINT` to export.

## 18. Real vs simulated data

| Source | Real or simulated | How the UI shows it |
|---|---|---|
| `incidentpilot-backend` host metrics (psutil) | Real | *Real host* tag |
| Services, metrics, logs and releases from connectors | Real | *Kubernetes*, *Loki* or *Elasticsearch* tag |
| RCAEval benchmark | Real telemetry, injected faults | Its own table on **Model evaluation** |
| Five demo microservices, their logs and deployments | Simulated | *Simulated* tag, hatched panels |
| Rack and CRAC sensor readings | Simulated | *Simulated sensors* tag, hatched panels |
| Anomaly scores, incidents | Computed by the ML model from the data above | *ML model* tag |
| Olostep search/scrape/answer results | Real web content | *Olostep* tag, source credibility |
| Cyberwave workspace, environments, twins | Real platform data | *Cyberwave* tag |
| Robot twin position, camera frames | Real platform output from a simulated twin | *Simulated observation* label |

## 19. Development progress and known limitations

| Item | Status |
|---|---|
| Backend API, monitoring loop, ML, agents, remediation, verification | Done, tested |
| Olostep integration | Done, live scrape verified |
| Cyberwave module | Done; auth and discovery verified live; missions untested live (no Go2 twin in workspace yet) |
| React dashboard (13 pages) | Done; type-checks and builds; not yet reviewed end to end in a browser |
| Docker Compose, Dockerfiles | Not started |
| Connectors (Kubernetes, Loki, Elasticsearch/OpenSearch, Prometheus) | Done; Kubernetes and Loki verified live on k3s |
| Evaluation on real telemetry | Done (RCAEval RE1, 250 faults) |
| GitHub Actions CI | Not started |
| docs/api.md, docs/olostep-integration.md | Not started (this README covers both) |

Known limitations:

- The five demo microservices are simulated. Real services come in through connectors or the ingestion API.
- Accuracy on real telemetry is measured on injected faults in two demo applications, not on production outages.
- Packet loss is often attributed to the wrong service (see [Evaluation](#evaluation)).
- The Kubernetes connector reads one namespace per connection, and Deployments and StatefulSets only (no DaemonSets or Jobs).
- Each log poll reads up to 1,000 lines; the next poll continues from there.
- Kubernetes and Loki were tested against a live k3s cluster. Elasticsearch/OpenSearch and Prometheus were tested against
  mocked responses only.
- The Cyberwave control API (SDK 0.7.x) has no cancel or emergency stop for a dispatched action; *Stop tracking*
  only stops IncidentPilot from following it.
- The frontend JavaScript bundle is ~850 kB minified (one chunk); code splitting is not done.
