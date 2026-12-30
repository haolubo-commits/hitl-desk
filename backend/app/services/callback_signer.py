"""Callback envelope builder, exponential backoff + jitter, and DLQ classifier."""

from __future__ import annotations

import random
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.core.signing import canonical_json_bytes, sign_payload
from app.models.approval import ApprovalStatus, RiskTier
from app.models.callback_delivery import DeliveryStatus

RETRYABLE_CLIENT_STATUSES: frozenset[int] = frozenset({408, 425, 429})


@dataclass(frozen=True)
class SignedCallbackEnvelope:
    """Canonical webhook body paired with HMAC-SHA256 headers ready for HTTP POST."""

    delivery_id: str
    event_type: str
    timestamp: int
    raw_body: bytes
    payload: dict[str, Any]
    signature_header: str
    headers: dict[str, str]


@dataclass(frozen=True)
class DeliveryClassification:
    """Retry/DLQ decision returned after an outbound webhook delivery attempt."""

    status: DeliveryStatus
    should_retry: bool
    dlq_reason: str | None = None


def build_signed_callback_envelope(
    *,
    secret: str,
    approval_id: str,
    idempotency_key: str,
    status: ApprovalStatus,
    risk_tier: RiskTier,
    version: int,
    required_approvals: int,
    approved_count: int,
    approvers: list[str] | tuple[str, ...] = (),
    external_ref: str | None = None,
    decision_summary: str | None = None,
    metadata: dict[str, Any] | None = None,
    event_type: str | None = None,
    delivery_id: str | None = None,
    timestamp: int | None = None,
) -> SignedCallbackEnvelope:
    """Build a canonical, HMAC-SHA256 signed agent resume callback envelope."""
    resolved_delivery_id = delivery_id or str(uuid.uuid4())
    resolved_event = event_type or f"approval.{status.value.lower()}"
    sent_dt = (
        datetime.fromtimestamp(timestamp, tz=timezone.utc)
        if timestamp is not None
        else datetime.now(timezone.utc)
    )

    payload: dict[str, Any] = {
        "delivery_id": resolved_delivery_id,
        "event_type": resolved_event,
        "sent_at": sent_dt.isoformat(),
        "approval_id": approval_id,
        "idempotency_key": idempotency_key,
        "external_ref": external_ref,
        "status": status.value,
        "risk_tier": risk_tier.value,
        "version": version,
        "required_approvals": required_approvals,
        "approved_count": approved_count,
        "approvers": list(approvers),
        "decision_summary": decision_summary,
        "metadata": metadata or {},
    }

    raw_body = canonical_json_bytes(payload)
    signed = sign_payload(secret=secret, raw_body=raw_body, timestamp=int(sent_dt.timestamp()))
    headers = {
        "Content-Type": "application/json",
        **signed.as_dict(delivery_id=resolved_delivery_id, event_type=resolved_event),
    }

    return SignedCallbackEnvelope(
        delivery_id=resolved_delivery_id,
        event_type=resolved_event,
        timestamp=signed.timestamp,
        raw_body=raw_body,
        payload=payload,
        signature_header=signed.signature,
        headers=headers,
    )


def calculate_backoff_delay(
    attempt: int,
    base_seconds: float = 2.0,
    max_seconds: float = 300.0,
    jitter_ratio: float = 1.0,
    rng: random.Random | None = None,
) -> float:
    """Compute exponential backoff with bounded full/partial jitter (seconds).

    ``attempt`` is 1-indexed (attempt 1 is the delay before retry #1).
    When ``jitter_ratio=1.0``, uses AWS-style full jitter ``uniform(0, cap)``.
    When ``jitter_ratio=0.0``, returns the deterministic exponential cap.
    """
    if attempt < 1:
        raise ValueError("attempt must be >= 1")
    if base_seconds <= 0 or max_seconds <= 0:
        raise ValueError("backoff bounds must be > 0")
    if not 0.0 <= jitter_ratio <= 1.0:
        raise ValueError("jitter_ratio must be between 0.0 and 1.0")

    cap = min(max_seconds, base_seconds * (2 ** (attempt - 1)))
    if jitter_ratio == 0.0:
        return round(cap, 4)

    generator = rng or random
    low = cap * (1.0 - jitter_ratio)
    return round(generator.uniform(low, cap), 4)


def build_retry_schedule(
    max_attempts: int,
    base_seconds: float = 2.0,
    max_seconds: float = 300.0,
    jitter_ratio: float = 1.0,
    rng: random.Random | None = None,
) -> list[float]:
    """Return backoff delays (in seconds) between each failed attempt until DLQ."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    return [
        calculate_backoff_delay(
            attempt=idx,
            base_seconds=base_seconds,
            max_seconds=max_seconds,
            jitter_ratio=jitter_ratio,
            rng=rng,
        )
        for idx in range(1, max_attempts)
    ]


def classify_delivery_outcome(
    *,
    http_status: int | None,
    attempt_count: int,
    max_attempts: int,
    error: str | None = None,
) -> DeliveryClassification:
    """Classify an outbound callback attempt into DELIVERED, RETRYING, or DLQ."""
    if http_status is not None and 200 <= http_status < 300:
        return DeliveryClassification(status=DeliveryStatus.DELIVERED, should_retry=False)

    # Permanent 4xx errors (e.g., 400, 401, 403, 404, 410, 422) go straight to DLQ.
    if (
        http_status is not None
        and 400 <= http_status < 500
        and http_status not in RETRYABLE_CLIENT_STATUSES
    ):
        return DeliveryClassification(
            status=DeliveryStatus.DLQ,
            should_retry=False,
            dlq_reason=f"non_retryable_http_{http_status}",
        )

    if attempt_count >= max_attempts:
        suffix = f"http_{http_status}" if http_status is not None else (error or "transport_error")
        return DeliveryClassification(
            status=DeliveryStatus.DLQ,
            should_retry=False,
            dlq_reason=f"max_attempts_exhausted:{suffix}",
        )

    return DeliveryClassification(status=DeliveryStatus.RETRYING, should_retry=True)
