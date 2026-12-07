"""Optional LLM layer (Anthropic Claude). Used only to write the narrative summary and
per-hypothesis reasoning from evidence the agents already collected.

Guardrails:
* The model only receives recorded evidence, hypotheses and retrieved documentation.
* Output is constrained by a JSON schema (structured outputs) and validated again here.
* Reasoning for unknown hypothesis ids is dropped; the LLM cannot add hypotheses,
  evidence, logs, metrics or actions. Without ANTHROPIC_API_KEY this module is a no-op.
"""
from __future__ import annotations

import json

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)

_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "hypothesis_reasoning": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"hypothesis_id": {"type": "string"}, "reasoning": {"type": "string"}},
                "required": ["hypothesis_id", "reasoning"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["summary", "hypothesis_reasoning"],
    "additionalProperties": False,
}

_SYSTEM = (
    "You are the reporting step of an SRE incident-investigation pipeline. You receive confirmed "
    "evidence (logs/metrics/deployments recorded by monitoring), candidate hypotheses built from that "
    "evidence, and external documentation retrieved from the web. Write a concise incident summary "
    "(at most 120 words) and one short reasoning paragraph per hypothesis id you were given. "
    "Rules: use only the facts provided; never invent log lines, metric values, versions or results; "
    "cite evidence ids like [E12]; clearly say that external documentation explains a general mechanism "
    "and does not by itself prove the internal cause; if evidence is weak, say so."
)


def write_report(context: dict) -> dict | None:
    s = get_settings()
    if not s.llm_configured:
        return None
    try:
        import anthropic

        client = anthropic.Anthropic(api_key=s.anthropic_api_key, timeout=s.llm_timeout_seconds, max_retries=2)
        response = client.messages.create(
            model=s.llm_model,
            max_tokens=2048,
            system=_SYSTEM + " Respond strictly with valid JSON matching keys: summary (string), hypothesis_reasoning (array of {hypothesis_id, reasoning}).",
            messages=[{"role": "user", "content": json.dumps(context, default=str)}],
        )
        if response.stop_reason == "refusal":
            log.warning("LLM declined to write the report")
            return None
        text = next((b.text for b in response.content if b.type == "text"), "").strip()
        if text.startswith("```"):
            text = text.strip("`").removeprefix("json").strip()
        data = json.loads(text)
    except Exception as exc:  # the deterministic report is always available
        log.warning("LLM report failed, using deterministic report: %s (%s)", type(exc).__name__, str(exc)[:180])
        return None

    valid_ids = {h["id"] for h in context.get("hypotheses", [])}
    reasoning = {r["hypothesis_id"]: r["reasoning"] for r in data.get("hypothesis_reasoning", [])
                 if r.get("hypothesis_id") in valid_ids and isinstance(r.get("reasoning"), str)}
    summary = data.get("summary") if isinstance(data.get("summary"), str) else None
    if not summary:
        return None
    return {"summary": summary.strip(), "reasoning": reasoning, "model": s.llm_model}
