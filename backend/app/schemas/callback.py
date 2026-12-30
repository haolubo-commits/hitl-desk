"""Pydantic v2 schemas for signed outbound resume callbacks & DLQ tracking."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.approval import ApprovalStatus, RiskTier
from app.models.callback_delivery import DeliveryStatus


class CallbackEnvelopeSchema(BaseModel):
    """Canonical webhook event payload signed with HMAC-SHA256."""

    delivery_id: str
    event_type: str = Field(examples=["approval.approved", "approval.rejected", "approval.expired"])
    sent_at: datetime
    approval_id: str
    idempotency_key: str
    external_ref: str | None = None
    status: ApprovalStatus
    risk_tier: RiskTier
    version: int
    required_approvals: int
    approved_count: int
    approvers: list[str] = Field(default_factory=list)
    decision_summary: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class CallbackDeliveryResponse(BaseModel):
    """Read schema for callback delivery attempts and DLQ inspection."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    approval_id: str
    event_type: str
    target_url: str
    status: DeliveryStatus
    attempt_count: int
    max_attempts: int
    last_http_status: int | None = None
    last_error: str | None = None
    dlq_reason: str | None = None
    next_attempt_at: datetime | None = None
    delivered_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
