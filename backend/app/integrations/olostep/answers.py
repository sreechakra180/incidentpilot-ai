"""Answers API: POST /v1/answers, GET /v1/answers/{answer_id}.

Fields the Answers agent cannot verify come back as "NOT_FOUND"; that is a valid outcome.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.integrations.olostep.client import OlostepClient, parse_json_content

NOT_FOUND = "NOT_FOUND"


@dataclass
class AnswerResult:
    id: str
    task: str
    answer: object  # parsed json_content
    sources: list[str] = field(default_factory=list)
    not_found_fields: list[str] = field(default_factory=list)
    fully_not_found: bool = False
    credits_consumed: float | None = None
    latency_ms: float | None = None


def _not_found_paths(value, prefix="") -> list[str]:
    out = []
    if isinstance(value, dict):
        for k, v in value.items():
            out += _not_found_paths(v, f"{prefix}.{k}" if prefix else k)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            out += _not_found_paths(v, f"{prefix}[{i}]")
    elif value == NOT_FOUND:
        out.append(prefix or "$")
    return out


def _leaf_count(value) -> int:
    if isinstance(value, dict):
        return sum(_leaf_count(v) for v in value.values())
    if isinstance(value, list):
        return sum(_leaf_count(v) for v in value) or 1
    return 1


def _parse(client: OlostepClient, data: dict) -> AnswerResult:
    r = data.get("result") or {}
    answer = parse_json_content(r.get("json_content"))
    if answer is None and r.get("json_hosted_url"):
        answer = parse_json_content(client.fetch_hosted(r["json_hosted_url"]))
    nf = _not_found_paths(answer)
    return AnswerResult(
        id=data.get("id", ""), task=data.get("task", ""), answer=answer, sources=r.get("sources") or [],
        not_found_fields=nf, fully_not_found=answer == NOT_FOUND or (bool(nf) and len(nf) == _leaf_count(answer)),
        credits_consumed=data.get("credits_consumed"), latency_ms=data.get("_latency_ms"),
    )


def create_answer(client: OlostepClient, task: str, json_format: dict | str | None = None) -> AnswerResult:
    body: dict = {"task": task}
    if json_format is not None:
        body["json_format"] = json_format
    return _parse(client, client.request("POST", "/answers", json_body=body, operation="answer"))


def get_answer(client: OlostepClient, answer_id: str) -> AnswerResult:
    return _parse(client, client.request("GET", f"/answers/{answer_id}", operation="answer_get"))
