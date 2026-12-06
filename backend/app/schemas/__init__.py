"""Request schemas (Pydantic) and a generic ORM → dict serializer for responses."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import inspect

from app.integrations.cyberwave.schemas import (  # noqa: F401
    InspectionDecisionRequest,
    InspectionPlanRequest,
    ProvisionRequest,
)


def row(obj, exclude: tuple[str, ...] = ()) -> dict | None:
    """Column values of an ORM object (relationships excluded; FastAPI encodes datetimes)."""
    if obj is None:
        return None
    return {a.key: getattr(obj, a.key) for a in inspect(obj).mapper.column_attrs if a.key not in exclude}


class InvestigateRequest(BaseModel):
    requested_by: str = Field(default="oncall", max_length=64)


class ResearchRequest(BaseModel):
    hypothesis_id: str | None = None  # default: top hypothesis of the latest report
    deep: bool = True


class ProposeActionRequest(BaseModel):
    action_type: str
    target_service: str
    parameters: dict = Field(default_factory=dict)
    reason: str = Field(default="Proposed manually by operator", max_length=1000)
    requested_by: str = Field(default="oncall", max_length=64)


class ApprovalRequest(BaseModel):
    action_id: int
    approver: str = Field(min_length=1, max_length=64)
    decision: Literal["approved", "rejected"]
    comment: str = Field(default="", max_length=1000)
    execute: bool = True  # run approved action → verification in the background


class VerifyRequest(BaseModel):
    action_id: int | None = None
    requested_by: str = Field(default="oncall", max_length=64)


class OlostepSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    limit: int = Field(default=8, ge=1, le=25)
    include_domains: list[str] | None = None
    exclude_domains: list[str] | None = None


class OlostepScrapeRequest(BaseModel):
    url: str = Field(pattern=r"^https?://", max_length=2000)
    formats: list[Literal["markdown", "html", "text", "json"]] = Field(default_factory=lambda: ["markdown"])


class OlostepAnswerRequest(BaseModel):
    task: str = Field(min_length=3, max_length=2000)
    json_format: dict | str | None = None


class OlostepMapRequest(BaseModel):
    url: str = Field(pattern=r"^https?://", max_length=2000)
    search_query: str | None = None
    top_n: int | None = Field(default=None, ge=1, le=500)


class OlostepCrawlRequest(BaseModel):
    start_url: str = Field(pattern=r"^https?://", max_length=2000)
    max_pages: int = Field(default=5, ge=1, le=25)


class AnomalyDetectionRequest(BaseModel):
    service: str
    samples: list[dict] = Field(min_length=1, max_length=500)


class TrainRequest(BaseModel):
    service: str
    source: Literal["simulated_baseline", "historical"] = "simulated_baseline"


class ScenarioRequest(BaseModel):
    scenario: str
    requested_by: str = Field(default="oncall", max_length=64)
