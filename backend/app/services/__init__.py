"""High-performance core services for HitlDesk."""

from app.services.callback_signer import (
    DeliveryClassification,
    SignedCallbackEnvelope,
    build_retry_schedule,
    build_signed_callback_envelope,
    calculate_backoff_delay,
    classify_delivery_outcome,
)
from app.services.payload_diff import diff_payloads, mask_sensitive_value
from app.services.risk_router import RiskAssessment, RiskInput, assess_risk
from app.services.state_machine import (
    ALLOWED_TRANSITIONS,
    TERMINAL_STATES,
    ApprovalSnapshot,
    DuplicateVoteError,
    InvalidTransitionError,
    OptimisticLockError,
    SelfApprovalError,
    StateMachineError,
    TerminalStateError,
    TransitionResult,
    assert_optimistic_version,
    evaluate_transition,
    validate_transition,
)

__all__ = [
    "ALLOWED_TRANSITIONS",
    "ApprovalSnapshot",
    "DeliveryClassification",
    "DuplicateVoteError",
    "InvalidTransitionError",
    "OptimisticLockError",
    "RiskAssessment",
    "RiskInput",
    "SelfApprovalError",
    "SignedCallbackEnvelope",
    "StateMachineError",
    "TERMINAL_STATES",
    "TerminalStateError",
    "TransitionResult",
    "assert_optimistic_version",
    "assess_risk",
    "build_retry_schedule",
    "build_signed_callback_envelope",
    "calculate_backoff_delay",
    "classify_delivery_outcome",
    "diff_payloads",
    "evaluate_transition",
    "mask_sensitive_value",
    "validate_transition",
]
