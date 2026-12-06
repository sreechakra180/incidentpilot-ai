"""A2A partner task API (documented: POST /api/v1/a2a, JSON-RPC 2.0, SSE stream).

The Python SDK has no A2A wrapper, so this uses the documented REST shape directly.
Disabled unless CYBERWAVE_A2A_ENABLED=true. Task text comes from IncidentPilot's mission
template (never free LLM output) and is only sent after human approval. Note: A2A routes to
whatever the Environment's control-plane policy allows; use a simulation-only environment.
"""
from __future__ import annotations

import json
import uuid

import httpx

from app.core.http import tls_verify

from app.core.config import get_settings
from app.integrations.cyberwave.client import CyberwaveAuthError, CyberwaveError, CyberwaveNotConfigured

TERMINAL = {"TASK_STATE_COMPLETED", "TASK_STATE_FAILED", "TASK_STATE_CANCELED", "TASK_STATE_REJECTED"}


def _headers(stream: bool) -> dict:
    s = get_settings()
    if not s.cyberwave_configured:
        raise CyberwaveNotConfigured("CYBERWAVE_API_KEY is not configured")
    h = {"Authorization": f"Bearer {s.cyberwave_api_key}", "Content-Type": "application/json"}
    if stream:
        h["Accept"] = "text/event-stream"
    return h


def _url() -> str:
    return get_settings().cyberwave_base_url.rstrip("/") + "/api/v1/a2a"


def iter_sse(lines):
    """Parse SSE frames: yields (event, data_json). Ignores comments / keep-alives."""
    event, data = None, []
    for raw in lines:
        line = raw.rstrip("\r")
        if line == "":
            if data:
                try:
                    yield event, json.loads("\n".join(data))
                except ValueError:
                    pass
            event, data = None, []
        elif line.startswith(":"):
            continue
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].strip())
    if data:
        try:
            yield event, json.loads("\n".join(data))
        except ValueError:
            pass


def send_task(text: str, store_id: str, message_id: str | None = None, timeout_s: float = 300, on_event=None) -> dict:
    body = {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": "message/stream",
            "params": {"message": {"role": "user", "messageId": message_id or f"incidentpilot-{uuid.uuid4()}",
                                   "parts": [{"kind": "text", "text": text}]},
                       "metadata": {"storeId": store_id}}}
    result: dict = {"task_id": None, "state": None, "summary": None, "events": 0}
    with httpx.Client(timeout=httpx.Timeout(timeout_s, connect=10), verify=tls_verify()) as c:
        with c.stream("POST", _url(), headers=_headers(True), json=body) as r:
            if r.status_code in (401, 403):
                raise CyberwaveAuthError("A2A rejected the token (needs workspace scope + A2A protocol access)")
            ctype = r.headers.get("content-type", "")
            if "text/event-stream" not in ctype:
                payload = json.loads(r.read() or b"{}")
                raise CyberwaveError(f"A2A request rejected: {payload.get('error') or payload}")
            for event, data in iter_sse(r.iter_lines()):
                result["events"] += 1
                if on_event:
                    on_event(event, data)
                d = data.get("data") or {}
                if data.get("type") == "task":
                    result["task_id"] = d.get("id")
                    result["state"] = (d.get("status") or {}).get("state")
                elif data.get("type") == "update":
                    result["state"] = d.get("state")
                    result["robots"] = (d.get("reasoning") or {}).get("robots")
                elif data.get("type") == "finished":
                    result.update(state=d.get("state"), summary=d.get("summary"), task_id=d.get("taskId") or result["task_id"])
                    break
                elif data.get("type") == "error":
                    result["error"] = data.get("message")
                    break
    return result


def rpc(method: str, task_id: str) -> dict:
    body = {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": method, "params": {"id": task_id}}
    with httpx.Client(timeout=30, verify=tls_verify()) as c:
        r = c.post(_url(), headers=_headers(False), json=body)
    if r.status_code in (401, 403):
        raise CyberwaveAuthError("A2A rejected the token")
    return r.json()


def get_task(task_id: str) -> dict:
    return rpc("tasks/get", task_id)


def cancel_task(task_id: str) -> dict:
    return rpc("tasks/cancel", task_id)
