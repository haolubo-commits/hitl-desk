"""Durable approval request model with optimistic locking, quorum, and SLA expiry."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.callback_delivery import CallbackDelivery
    from app.models.decision import ApprovalDecision
    from app.models.policy import ApprovalPolicy

# Use JSONB on PostgreSQL for indexing/performance and JSON elsewhere (e.g., SQLite tests).
JSONPayload = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ApprovalStatus(str, enum.Enum):
    """Finite-state machine lifecycle states for an approval request."""

    PENDING = "PENDING"
    ESCALATED = "ESCALATED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class RiskTier(str, enum.Enum):
    """Deterministic risk tiers controlling quorum, SLA, and escalation."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ApprovalRequest(Base):
    """Represents a single gated agent action awaiting human decision."""

    __tablename__ = "approval_requests"
    __table_args__ = (
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("risk_score >= 0.0 AND risk_score <= 1.0", name="risk_score_bounds"),
        CheckConstraint("required_approvals >= 1", name="required_approvals_positive"),
        CheckConstraint("approved_count >= 0", name="approved_count_non_negative"),
        CheckConstraint("escalation_tier >= 0", name="escalation_tier_non_negative"),
        Index("ix_approval_requests_status_expires", "status", "expires_at"),
        Index("ix_approval_requests_risk_status", "risk_tier", "status"),
        Index("ix_approval_requests_requester_created", "requester_id", "created_at"),
        Index("ix_approval_requests_external_ref", "external_ref"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    # Mandatory idempotency key prevents duplicate execution from agent retries.
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    external_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    policy_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("approval_policies.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Action metadata
    action_type: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    environment: Mapped[str] = mapped_column(String(32), nullable=False, default="production")
    requester_id: Mapped[str] = mapped_column(String(160), nullable=False)
    requester_role: Mapped[str | None] = mapped_column(String(80), nullable=True)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Risk quantification inputs & results
    monetary_amount_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    affected_rows: Mapped[int | None] = mapped_column(Integer, nullable=True)
    risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    risk_tier: Mapped[RiskTier] = mapped_column(
        SAEnum(RiskTier, name="risk_tier", native_enum=False, length=16),
        nullable=False,
        default=RiskTier.MEDIUM,
    )
    risk_factors: Mapped[list[str]] = mapped_column(JSONPayload, nullable=False, default=list)

    # FSM state & optimistic locking version counter
    status: Mapped[ApprovalStatus] = mapped_column(
        SAEnum(ApprovalStatus, name="approval_status", native_enum=False, length=24),
        nullable=False,
        default=ApprovalStatus.PENDING,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    # Governance: quorum, separation of duties, escalation tier
    required_approvals: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    approved_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    enforce_sod: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    escalation_tier: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    assigned_group: Mapped[str] = mapped_column(String(120), nullable=False, default="oncall-reviewers")
    auto_expire: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Structured payloads & computed redacted diff for operator triage
    before_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONPayload, nullable=True)
    after_payload: Mapped[dict[str, Any]] = mapped_column(JSONPayload, nullable=False, default=dict)
    diff_summary: Mapped[dict[str, Any]] = mapped_column(JSONPayload, nullable=False, default=dict)
    context_metadata: Mapped[dict[str, Any]] = mapped_column(JSONPayload, nullable=False, default=dict)

    # Resume callback target
    callback_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)

    # SLA & lifecycle timestamps
    sla_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=3600)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    # SQLAlchemy optimistic concurrency control (raises StaleDataError on version mismatch).
    __mapper_args__ = {"version_id_col": version}

    policy: Mapped[ApprovalPolicy | None] = relationship("ApprovalPolicy", back_populates="approvals")
    decisions: Mapped[list[ApprovalDecision]] = relationship(
        "ApprovalDecision",
        back_populates="approval",
        cascade="all, delete-orphan",
        order_by="ApprovalDecision.created_at",
    )
    callback_deliveries: Mapped[list[CallbackDelivery]] = relationship(
        "CallbackDelivery",
        back_populates="approval",
        cascade="all, delete-orphan",
        order_by="CallbackDelivery.created_at",
    )
