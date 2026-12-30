"""Immutable decision & audit event model with hash-chain support."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import (
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.approval import ApprovalRequest


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DecisionAction(str, enum.Enum):
    """Actions recorded in the immutable approval decision trail."""

    APPROVE = "APPROVE"
    REJECT = "REJECT"
    ESCALATE = "ESCALATE"
    EXPIRE = "EXPIRE"
    CANCEL = "CANCEL"


class ApprovalDecision(Base):
    """Records a single reviewer vote or system transition for an approval request."""

    __tablename__ = "approval_decisions"
    __table_args__ = (
        UniqueConstraint("approval_id", "actor_id", "action", name="approval_actor_action"),
        Index("ix_approval_decisions_approval_created", "approval_id", "created_at"),
        Index("ix_approval_decisions_actor_created", "actor_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    approval_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("approval_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_id: Mapped[str] = mapped_column(String(160), nullable=False)
    actor_role: Mapped[str | None] = mapped_column(String(80), nullable=True)
    action: Mapped[DecisionAction] = mapped_column(
        SAEnum(DecisionAction, name="decision_action", native_enum=False, length=24),
        nullable=False,
    )
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Snapshot of state & optimistic lock version at decision time
    previous_status: Mapped[str] = mapped_column(String(24), nullable=False)
    resulting_status: Mapped[str] = mapped_column(String(24), nullable=False)
    approval_version: Mapped[int] = mapped_column(Integer, nullable=False)

    # Tamper-evident hash chain fields (populated by Day 2 audit service)
    prev_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    entry_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    approval: Mapped[ApprovalRequest] = relationship("ApprovalRequest", back_populates="decisions")
