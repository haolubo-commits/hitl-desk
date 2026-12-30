"""Pydantic v2 schemas for risk & escalation routing policies."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.approval import RiskTier


class PolicyCreateRequest(BaseModel):
    """Create or configure a deterministic approval routing policy."""

    name: str = Field(min_length=2, max_length=120)
    description: str | None = None
    action_pattern: str = Field(min_length=1, max_length=160, examples=["billing.*"])
    environment: str | None = Field(default=None, max_length=32)
    min_risk_tier: RiskTier = RiskTier.MEDIUM
    required_approvals: int = Field(default=1, ge=1, le=10)
    sla_seconds: int = Field(default=3600, ge=60, le=604800)
    enforce_sod: bool = True
    escalation_group: str = Field(default="security-oncall", max_length=120)
    auto_expire: bool = True
    is_active: bool = True
    conditions: dict[str, Any] = Field(default_factory=dict)


class PolicyResponse(BaseModel):
    """Read schema for a stored approval policy."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str | None = None
    action_pattern: str
    environment: str | None = None
    min_risk_tier: RiskTier
    required_approvals: int
    sla_seconds: int
    enforce_sod: bool
    escalation_group: str
    auto_expire: bool
    is_active: bool
    conditions: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
