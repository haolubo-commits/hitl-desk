"""Pydantic v2 schemas for approval requests, decisions, and payload diffs."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from app.models.approval import ApprovalStatus, RiskTier
from app.models.decision import DecisionAction


class DiffEntrySchema(BaseModel):
    """Single atomic field change between before and after payloads."""

    path: str
    change_type: str = Field(description="added | removed | modified")
    before: Any = None
    after: Any = None
    redacted: bool = False


class PayloadDiffSchema(BaseModel):
    """Structured diff summary rendered in operator triage views."""

    added_count: int = 0
    removed_count: int = 0
    modified_count: int = 0
    redacted_count: int = 0
    total_changes: int = 0
    entries: list[DiffEntrySchema] = Field(default_factory=list)


class ApprovalCreateRequest(BaseModel):
    """Inbound payload to enqueue a durable human approval request."""

    idempotency_key: str = Field(min_length=3, max_length=255)
    external_ref: str | None = Field(default=None, max_length=255)
    action_type: str = Field(min_length=2, max_length=120, examples=["billing.refund"])
    environment: str = Field(default="production", max_length=32)
    requester_id: str = Field(min_length=2, max_length=160)
    requester_role: str | None = Field(default=None, max_length=80)
    summary: str = Field(min_length=4, max_length=500)
    rationale: str | None = None

    monetary_amount_usd: float | None = Field(default=None, ge=0.0)
    affected_rows: int | None = Field(default=None, ge=0)
    is_irreversible: bool = False
    modifies_privileges: bool = False

    before_payload: dict[str, Any] | None = None
    after_payload: dict[str, Any] = Field(default_factory=dict)
    context_metadata: dict[str, Any] = Field(default_factory=dict)
    callback_url: HttpUrl | None = None
    sla_seconds_override: int | None = Field(default=None, ge=60, le=604800)


class ApprovalDecisionRequest(BaseModel):
    """Payload to cast a decision vote or trigger escalation/cancellation."""

    actor_id: str = Field(min_length=2, max_length=160)
    actor_role: str | None = Field(default=None, max_length=80)
    action: DecisionAction
    expected_version: int = Field(ge=1, description="Optimistic lock version seen by caller")
    comment: str | None = Field(default=None, max_length=2000)


class ApprovalDecisionResponse(BaseModel):
    """Read representation of an immutable approval decision record."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    approval_id: str
    actor_id: str
    actor_role: str | None = None
    action: DecisionAction
    comment: str | None = None
    previous_status: str
    resulting_status: str
    approval_version: int
    prev_hash: str | None = None
    entry_hash: str | None = None
    created_at: datetime


class ApprovalSummaryResponse(BaseModel):
    """Compact approval row used in queue listings and dashboards."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    idempotency_key: str
    external_ref: str | None = None
    action_type: str
    environment: str
    requester_id: str
    summary: str
    risk_score: float
    risk_tier: RiskTier
    status: ApprovalStatus
    version: int
    required_approvals: int
    approved_count: int
    escalation_tier: int
    assigned_group: str
    expires_at: datetime
    created_at: datetime


class ApprovalResponse(ApprovalSummaryResponse):
    """Full approval detail including structured diff, metadata, and decisions."""

    model_config = ConfigDict(from_attributes=True)

    requester_role: str | None = None
    rationale: str | None = None
    monetary_amount_usd: float | None = None
    affected_rows: int | None = None
    risk_factors: list[str] = Field(default_factory=list)
    enforce_sod: bool = True
    auto_expire: bool = True
    diff_summary: dict[str, Any] = Field(default_factory=dict)
    context_metadata: dict[str, Any] = Field(default_factory=dict)
    callback_url: str | None = None
    sla_seconds: int
    escalated_at: datetime | None = None
    resolved_at: datetime | None = None
    updated_at: datetime
    decisions: list[ApprovalDecisionResponse] = Field(default_factory=list)
