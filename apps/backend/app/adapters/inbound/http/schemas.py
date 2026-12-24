"""Pydantic request schemas for FastAPI HTTP inbound adapter."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class UAVCommand(BaseModel):
    command: Literal["RTH", "HOVER", "RESUME", "LAND"]
    reason: str = ""


class SwarmCommandRequest(BaseModel):
    command: Literal["SWARM_RTH", "FORMATION_SYNC"]
    formation: Literal["CIRCLE", "V_SHAPE"] = "CIRCLE"
    radius_km: float = Field(default=0.5, gt=0.05, le=5.0)
    angular_speed: float = Field(default=0.08, gt=0.0, le=1.0)
    base_alt: float = Field(default=60.0, ge=10.0, le=500.0)
    lead_time_sec: float = Field(default=2.0, ge=0.2, le=30.0)
