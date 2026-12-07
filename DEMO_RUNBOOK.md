# IncidentPilot AI — Demo Runbook & Recording Script

**Hackathon:** Homingo Hack Days Edition 01 (Track: Automation)  
**Problem Statement:** B3 – The AI On-Call Engineer

---

## 1. One-Click Startup (Windows)

From the repository root (`c:\Users\SREEJA\Desktop\IncidentPilot AI`), run:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_demo.ps1
```

This starts and verifies:
- **Frontend:** `http://localhost:5173`
- **Backend Health:** `http://localhost:8000/api/health`
- **API Docs:** `http://localhost:8000/docs`
- **Logs:** `logs/backend.log`, `logs/backend.err.log`, `logs/frontend.log`, `logs/frontend.err.log`

Both services stay running in the background so you can open the browser and record.

To stop them later:
```powershell
Get-NetTCPConnection -LocalPort 8000,5173 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
```

---

## 2. What Is Real vs. Simulated

- **Real / Live Integrations:**
  - FastAPI backend, SQLite persistence (`backend/data/incidentpilot.db`), Prometheus `/metrics` exporter, and real host metrics (`psutil` on `incidentpilot-backend`).
  - Scikit-learn **Isolation Forest** + statistical anomaly detection pipeline.
  - **LangGraph** multi-agent orchestration (Monitoring → Investigation → Physical Investigation → Root Cause Analysis → Olostep Research → Security → Correlation → Remediation → Verification).
  - **Olostep REST API** (`https://api.olostep.com/v1`) — credit-checked live scrape of official US EPA ENERGY STAR / ASHRAE data-centre guidance.
  - **Cyberwave Python SDK** (`https://api.cyberwave.com`) — live workspace/digital-twin discovery (`Unitree Go2` + `Standard Camera`), twin telemetry, camera frame retrieval, and bounded simulated inspection (preview/simulation only; A2A is disabled due to token permissions).
- **Simulated (Clearly Labelled):**
  - Service telemetry (`payments-service`, `auth-service`, `api-gateway`, `order-db`, `redis-cache`) and DC1 environmental sensors (`Server Rack 04` temperature, humidity, vibration).
  - Predefined safe remediation actions (`restore_cooling`, `rollback_deployment`, `scale_service`, `restart_service`).

---

## 3. 2–3 Minute Video Demonstration Script

> **Tip:** Start with `http://localhost:5173` open on **Overview**, all faults cleared (`Clear faults` button if any old demo is active).

### 0:00 – 0:20 | Intro & Overview Dashboard
- **On screen:** Overview Dashboard (`http://localhost:5173`).
- **Say:** *"Hi, I'm presenting IncidentPilot AI for Problem Statement B3 — The AI On-Call Engineer. When a production outage hits, on-call engineers lose critical minutes correlating metrics, logs, physical infrastructure alerts, and scattered documentation. IncidentPilot AI acts as an autonomous virtual on-call engineer with human-in-the-loop safety."*
- **Point out:** The top status strip (Backend live, Database up, Olostep & Cyberwave connected), the live telemetry strip (Rack temperature, CPU, Memory, Latency, Error rate), and the pipeline tracker at `HEALTHY`.

### 0:20 – 0:50 | Trigger the Demo Incident
- **Action:** Click **`START DEMO INCIDENT`** at the top right of the Overview page.
- **On screen:** Watch the Rack Temperature jump, `ANOMALY DETECTED` and `INVESTIGATION RUNNING` light up, and the new `PHYSICAL INFRASTRUCTURE ANOMALY: Server Rack 04` incident appear under **Active incidents**.
- **Say:** *"I've just triggered a simulated data-centre cooling fault on Server Rack 04. Our Scikit-learn Isolation Forest pipeline immediately detects the temperature anomaly alongside CPU thermal throttling on `payments-service` and opens an incident."*

### 0:50 – 1:30 | AI Root Cause Investigation & Olostep Intelligence
- **Action:** Click **`Inspect details →`** (or open **AI investigation** in the sidebar), then briefly open **Olostep intelligence**.
- **On screen:** Show confirmed evidence (physical telemetry + software logs/metrics), root cause hypotheses with confidence score, and the **Olostep** retrieved official ENERGY STAR / ASHRAE documentation with source URL.
- **Say:** *"Our LangGraph agents gather confirmed logs and metrics, separate confirmed evidence from hypotheses, and call Olostep to retrieve official data-centre thermal guidance—grounding the root cause with cited source URLs."*

### 1:30 – 2:05 | Cyberwave Physical Operations & Robot Inspection
- **Action:** Open **Physical operations → Cyberwave overview** and **Robot inspection** in the sidebar.
- **On screen:** Show the discovered Cyberwave workspace and existing twins (`Unitree Go2` + `Standard Camera`), then click **Approve** on the pending simulated inspection mission (if waiting) and show the simulated robot telemetry and camera observation.
- **Say:** *"Because this is a physical rack anomaly, IncidentPilot connects to Cyberwave's digital twin SDK, discovers our Unitree Go2 and camera twins, and runs a bounded simulated inspection—never touching real hardware."*

### 2:05 – 2:35 | Human-Approved Remediation & Recovery Verification
- **Action:** Open **Remediation** in the sidebar → click **Approve & Execute** on the recommended `restore_cooling` action. Wait ~10–15 seconds, then open **Recovery verification**.
- **On screen:** Show the action executing and **Recovery verification** confirming rack temperature and service metrics returned to normal, with the incident marked **Resolved**.
- **Say:** *"Notice IncidentPilot never executes arbitrary LLM shell commands. Only allowlisted, human-approved actions run, followed by automatic recovery verification and a full audit trail. That's IncidentPilot AI."*

---

## 4. Troubleshooting

- **Backend won't start:** Check `logs/backend.err.log`. Ensure `backend/.venv` exists and port `8000` is free.
- **Frontend shows "Backend unreachable":** Verify `http://localhost:8000/api/health` returns `{"status":"ok",...}`.
- **Olostep shows skipped/insufficient credits:** Check `GET http://localhost:8000/api/olostep/status` for remaining credits. Cached scrapes are reused automatically.
- **Cyberwave inspection:** Ensure `CYBERWAVE_CONTROL_MODE=preview` in `backend/.env` for free kinematic preview mode.
