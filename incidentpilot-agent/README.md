# IncidentPilot Local Monitoring Agent

Lightweight, privacy-preserving agent for connecting locally running applications (**FastAPI, Flask, Django, Express.js, Go, Docker**) to **IncidentPilot AI**.

> **Note:** Until `incidentpilot-agent` is published to PyPI via `.github/workflows/publish-agent.yml`, install from the built wheel in `incidentpilot-agent/dist/`.

## Quick Start

```bash
pip install incidentpilot-agent   # or pip install ./dist/incidentpilot_agent-0.1.0-py3-none-any.whl
incidentpilot init --server https://your-incidentpilot-api.example.com
incidentpilot connect
incidentpilot monitor
```

## Framework Integration Examples

- **FastAPI / Flask / Django:** Point `incidentpilot init --logs /path/to/app.log --processes python` at your app's log file and process, or send HTTP latency/errors directly via `/api/ingest/metrics`.
- **Express.js (Node.js):** Point `incidentpilot init --runtime node --processes node --logs /path/to/express.log` to stream process health and error logs with automatic secret redaction.

## Security Guarantees
- Never scans arbitrary personal files or collects source code.
- Redacts `Bearer`, `sk-ant-*`, `ip_*`, and `password=/api_key=` tokens before upload.
- Uses one-time enrollment tokens (`ipe_...`) exchanged for short-lived, revocable agent JWTs.
