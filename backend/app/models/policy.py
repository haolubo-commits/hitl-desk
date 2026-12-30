"""Risk & escalation policy model for deterministic approval routing."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum as SAEnum,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.approval import RiskTier

if TYPE_CHECKING:
    from app.models.approval import ApprovalRequest

JSONPayload = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ApprovalPolicy(Base):
    """Configurable routing rules applied when requests match an action pattern."""

    __tablename__ = "approval_policies"
    __table_args__ = (
        CheckConstraint("required_approvals >= 1", name="policy_required_approvals_positive"),
        CheckConstraint("sla_seconds >= 60", name="policy_sla_positive"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    action_pattern: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    environment: Mapped[str | None] = mapped_column(String(32), nullable=True)

    min_risk_tier: Mapped[RiskTier] = mapped_column(
        SAEnum(RiskTier, name="policy_min_risk_tier", native_enum=False, length=16),
        nullable=False,
        default=RiskTier.MEDIUM,
    )
    required_approvals: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sla_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=3600)
    enforce_sod: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    escalation_group: Mapped[str] = mapped_column(String(120), nullable=False, default="security-oncall")
    auto_expire: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    # Extra matching conditions (e.g., monetary threshold overrides)
    conditions: Mapped[dict[str, Any]] = mapped_column(JSONPayload, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    approvals: Mapped[list[ApprovalRequest]] = relationship("ApprovalRequest", back_populates="policy")
