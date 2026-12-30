"""Strict finite-state machine for durable approvals with SoD, quorum, and locking."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.models.approval import ApprovalStatus
from app.models.decision import DecisionAction

TERMINAL_STATES: frozenset[ApprovalStatus] = frozenset(
    {
        ApprovalStatus.APPROVED,
        ApprovalStatus.REJECTED,
        ApprovalStatus.EXPIRED,
        ApprovalStatus.CANCELLED,
    }
)

ALLOWED_TRANSITIONS: dict[ApprovalStatus, frozenset[ApprovalStatus]] = {
    ApprovalStatus.PENDING: frozenset(
        {
            ApprovalStatus.PENDING,  # partial quorum vote (version increments)
            ApprovalStatus.ESCALATED,
            ApprovalStatus.APPROVED,
            ApprovalStatus.REJECTED,
            ApprovalStatus.EXPIRED,
            ApprovalStatus.CANCELLED,
        }
    ),
    ApprovalStatus.ESCALATED: frozenset(
        {
            ApprovalStatus.ESCALATED,  # partial quorum vote or further escalation tier
            ApprovalStatus.APPROVED,
            ApprovalStatus.REJECTED,
            ApprovalStatus.EXPIRED,
            ApprovalStatus.CANCELLED,
        }
    ),
    ApprovalStatus.APPROVED: frozenset(),
    ApprovalStatus.REJECTED: frozenset(),
    ApprovalStatus.EXPIRED: frozenset(),
    ApprovalStatus.CANCELLED: frozenset(),
}


class StateMachineError(Exception):
    """Base error raised when an approval transition violates invariants."""


class TerminalStateError(StateMachineError):
    """Raised when attempting to mutate an approval in a terminal state."""


class InvalidTransitionError(StateMachineError):
    """Raised when a status transition is forbidden by the state graph."""


class OptimisticLockError(StateMachineError):
    """Raised when caller's expected version does not match current version."""


class SelfApprovalError(StateMachineError):
    """Raised when requester attempts to approve their own request under SoD."""


class DuplicateVoteError(StateMachineError):
    """Raised when the same actor casts a duplicate approval vote."""


@dataclass(frozen=True)
class ApprovalSnapshot:
    """Immutable view of an approval's governance state for pure FSM evaluation."""

    status: ApprovalStatus
    version: int
    requester_id: str
    required_approvals: int
    expires_at: datetime
    enforce_sod: bool = True
    auto_expire: bool = True
    escalation_tier: int = 0
    existing_approvers: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class TransitionResult:
    """Computed outcome of a validated state transition."""

    previous_status: ApprovalStatus
    next_status: ApprovalStatus
    previous_version: int
    next_version: int
    approved_count: int
    required_approvals: int
    quorum_met: bool
    escalation_tier: int
    is_terminal: bool
    distinct_approvers: frozenset[str]
    resolved_at: datetime | None
    escalated_at: datetime | None


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def assert_optimistic_version(current_version: int, expected_version: int) -> None:
    """Guard against lost updates and concurrent double-approval races."""
    if current_version != expected_version:
        raise OptimisticLockError(
            f"Optimistic lock conflict: expected version {expected_version}, "
            f"but current version is {current_version}."
        )


def validate_transition(current_status: ApprovalStatus, target_status: ApprovalStatus) -> None:
    """Validate that moving from ``current_status`` to ``target_status`` is legal."""
    if current_status in TERMINAL_STATES:
        raise TerminalStateError(
            f"Approval is already in terminal state {current_status.value}; "
            f"transition to {target_status.value} is forbidden."
        )
    allowed = ALLOWED_TRANSITIONS.get(current_status, frozenset())
    if target_status not in allowed:
        raise InvalidTransitionError(
            f"Illegal transition from {current_status.value} to {target_status.value}."
        )


def evaluate_transition(
    snapshot: ApprovalSnapshot,
    action: DecisionAction,
    actor_id: str,
    expected_version: int,
    now: datetime | None = None,
) -> TransitionResult:
    """Evaluate a decision action against strict FSM, SoD, SLA, and quorum rules."""
    current_time = _ensure_utc(now or datetime.now(timezone.utc))
    expires_at = _ensure_utc(snapshot.expires_at)

    assert_optimistic_version(snapshot.version, expected_version)

    if snapshot.status in TERMINAL_STATES:
        raise TerminalStateError(
            f"Cannot apply {action.value} to approval in terminal state {snapshot.status.value}."
        )

    if snapshot.required_approvals < 1:
        raise StateMachineError("required_approvals must be at least 1.")

    # Enforce SLA deadline for live decision actions so stale approvals cannot execute.
    if (
        snapshot.auto_expire
        and action in {DecisionAction.APPROVE, DecisionAction.REJECT, DecisionAction.ESCALATE}
        and current_time >= expires_at
    ):
        validate_transition(snapshot.status, ApprovalStatus.EXPIRED)
        raise InvalidTransitionError(
            f"Approval SLA expired at {expires_at.isoformat()}; action {action.value} rejected."
        )

    normalized_actor = actor_id.strip()
    if not normalized_actor:
        raise StateMachineError("actor_id must not be empty.")

    distinct_approvers = set(snapshot.existing_approvers)
    escalation_tier = snapshot.escalation_tier
    escalated_at: datetime | None = None
    resolved_at: datetime | None = None

    if action == DecisionAction.APPROVE:
        if snapshot.enforce_sod and normalized_actor == snapshot.requester_id.strip():
            raise SelfApprovalError(
                f"Separation-of-duties violation: requester '{normalized_actor}' "
                "cannot approve their own request."
            )
        if normalized_actor in distinct_approvers:
            raise DuplicateVoteError(
                f"Actor '{normalized_actor}' has already approved this request."
            )
        distinct_approvers.add(normalized_actor)
        quorum_met = len(distinct_approvers) >= snapshot.required_approvals
        next_status = ApprovalStatus.APPROVED if quorum_met else snapshot.status
        if quorum_met:
            resolved_at = current_time

    elif action == DecisionAction.REJECT:
        next_status = ApprovalStatus.REJECTED
        quorum_met = False
        resolved_at = current_time

    elif action == DecisionAction.ESCALATE:
        next_status = ApprovalStatus.ESCALATED
        quorum_met = False
        escalation_tier += 1
        escalated_at = current_time

    elif action == DecisionAction.EXPIRE:
        next_status = ApprovalStatus.EXPIRED
        quorum_met = False
        resolved_at = current_time

    elif action == DecisionAction.CANCEL:
        next_status = ApprovalStatus.CANCELLED
        quorum_met = False
        resolved_at = current_time

    else:  # pragma: no cover - defensive guard for future enum additions
        raise InvalidTransitionError(f"Unsupported decision action: {action!r}")

    validate_transition(snapshot.status, next_status)

    return TransitionResult(
        previous_status=snapshot.status,
        next_status=next_status,
        previous_version=snapshot.version,
        next_version=snapshot.version + 1,
        approved_count=len(distinct_approvers),
        required_approvals=snapshot.required_approvals,
        quorum_met=quorum_met,
        escalation_tier=escalation_tier,
        is_terminal=next_status in TERMINAL_STATES,
        distinct_approvers=frozenset(distinct_approvers),
        resolved_at=resolved_at,
        escalated_at=escalated_at,
    )
