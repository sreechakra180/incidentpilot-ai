"""API schemas for the Cyberwave / physical-infrastructure routes."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class InspectionPlanRequest(BaseModel):
    asset_key: str = Field(examples=["rack-04"])
    incident_id: int | None = None
    distance_m: float = Field(default=1.0, gt=0, le=5)
    channel: Literal["control_agent", "a2a"] = "control_agent"
    requested_by: str = "oncall"


class InspectionDecisionRequest(BaseModel):
    mission_id: int
    approver: str = Field(min_length=1, max_length=64)
    decision: Literal["approved", "rejected"]
    comment: str = Field(default="", max_length=1000)


class ProvisionRequest(BaseModel):
    confirm: bool = False
    environment_uuid: str | None = None
