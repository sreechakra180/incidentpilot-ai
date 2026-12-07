"""Typed agent state and typed agent outputs.

The four evidence classes are kept separate on purpose:
confirmed evidence / hypotheses / external documentation / recommended actions.
"""
from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, Field

Classification = Literal["confirmed_evidence", "hypothesis", "external_documentation", "recommended_action"]


class Evidence(BaseModel):
    id: int  # EvidenceRecord id in the DB — hypotheses may only cite these
    classification: Classification = "confirmed_evidence"
    kind: str
    service: str | None = None
    source: str
    title: str
    content: str
    observed_at: str | None = None
    data: dict = Field(default_factory=dict)


class Hypothesis(BaseModel):
    id: str
    title: str
    category: str
    description: str
    component: str
    confidence: float = Field(ge=0, le=1)
    confidence_label: Literal["high", "medium", "low"]
    supporting_evidence_ids: list[int]
    missing_signals: list[str] = Field(default_factory=list)
    research_query: str
    doc_domains: list[str] = Field(default_factory=list)
    reference_url: str | None = None
    keywords: list[str] = Field(default_factory=list)
    target_service: str
    deployment: dict | None = None
    reasoning: str = ""
    evidence_record_id: int | None = None


class ExternalDoc(BaseModel):
    id: int | None = None  # EvidenceRecord id
    research_id: int | None = None  # OlostepResearch id
    hypothesis_id: str
    operation: Literal["search", "scrape", "answer"]
    url: str
    title: str
    credibility: Literal["official", "community", "unverified"]
    credibility_score: float
    excerpt: str = ""


class Correlation(BaseModel):
    hypothesis_id: str
    source_url: str
    verdict: Literal["supports", "does_not_support", "inconclusive"]
    matched_terms: list[str]
    explanation: str


class SecurityFinding(BaseModel):
    type: Literal["internal_log_signal", "external_advisory_lead", "not_applicable"]
    title: str
    detail: str
    source: str | None = None
    severity: Literal["info", "low", "medium", "high"] = "info"


class Recommendation(BaseModel):
    action_id: int
    action_type: str
    target_service: str
    risk_level: str
    hypothesis_id: str | None


class InvestigationState(TypedDict, total=False):
    incident_id: int
    service: str
    scope_services: list[str]
    abnormal_features: list[dict]
    evidence: list[dict]  # Evidence dicts (confirmed only)
    hypotheses: list[dict]
    external_docs: list[dict]
    answers: list[dict]
    security_findings: list[dict]
    correlations: list[dict]
    recommendations: list[dict]
    summary: str
    llm_used: bool
    halt: bool
    notes: Annotated[list[str], operator.add]
    errors: Annotated[list[str], operator.add]


class RemediationState(TypedDict, total=False):
    incident_id: int
    action_id: int
    actor: str
    approved: bool
    execution: dict
    verification: dict
    notes: Annotated[list[str], operator.add]
    errors: Annotated[list[str], operator.add]
