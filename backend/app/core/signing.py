"""HMAC-SHA256 webhook payload signing and replay-safe constant-time verification."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any

SIGNATURE_VERSION = "v1"
SIGNATURE_HEADER = "X-HitlDesk-Signature"
TIMESTAMP_HEADER = "X-HitlDesk-Timestamp"
DELIVERY_ID_HEADER = "X-HitlDesk-Delivery-Id"
EVENT_HEADER = "X-HitlDesk-Event"


@dataclass(frozen=True)
class SignedHeaders:
    """HTTP headers attached to outbound resume callbacks."""

    timestamp: int
    signature: str

    def as_dict(self, delivery_id: str | None = None, event_type: str | None = None) -> dict[str, str]:
        headers = {
            SIGNATURE_HEADER: self.signature,
            TIMESTAMP_HEADER: str(self.timestamp),
        }
        if delivery_id:
            headers[DELIVERY_ID_HEADER] = delivery_id
        if event_type:
            headers[EVENT_HEADER] = event_type
        return headers


def canonical_json_bytes(payload: Any) -> bytes:
    """Serialize payload deterministically so retries produce identical signatures."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


def _compute_digest(secret: str, timestamp: int, raw_body: bytes) -> str:
    signing_input = f"{timestamp}.".encode("utf-8") + raw_body
    digest = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).hexdigest()
    return f"{SIGNATURE_VERSION}={digest}"


def sign_payload(secret: str, raw_body: bytes | str, timestamp: int | None = None) -> SignedHeaders:
    """Sign raw webhook body bytes with HMAC-SHA256 bound to a Unix timestamp."""
    if not secret:
        raise ValueError("Webhook signing secret must not be empty.")
    body_bytes = raw_body.encode("utf-8") if isinstance(raw_body, str) else raw_body
    ts = int(time.time()) if timestamp is None else int(timestamp)
    signature = _compute_digest(secret, ts, body_bytes)
    return SignedHeaders(timestamp=ts, signature=signature)


def verify_signature(
    secret: str,
    raw_body: bytes | str,
    signature_header: str | None,
    timestamp_header: str | int | None,
    tolerance_seconds: int = 300,
    now: int | None = None,
) -> tuple[bool, str]:
    """Verify an HMAC-SHA256 webhook signature and enforce a timestamp replay window.

    Returns ``(True, "ok")`` on success, or ``(False, reason)`` on any failure.
    """
    if not secret:
        return False, "missing_secret"
    if not signature_header:
        return False, "missing_signature"
    if timestamp_header is None or str(timestamp_header).strip() == "":
        return False, "missing_timestamp"

    try:
        signed_ts = int(str(timestamp_header).strip())
    except ValueError:
        return False, "invalid_timestamp"

    current_ts = int(time.time()) if now is None else int(now)
    skew = abs(current_ts - signed_ts)
    if skew > tolerance_seconds:
        return False, f"timestamp_outside_window:{skew}s>{tolerance_seconds}s"

    prefix = f"{SIGNATURE_VERSION}="
    if not signature_header.startswith(prefix):
        return False, "unsupported_signature_version"

    body_bytes = raw_body.encode("utf-8") if isinstance(raw_body, str) else raw_body
    expected = _compute_digest(secret, signed_ts, body_bytes)

    if not hmac.compare_digest(expected, signature_header):
        return False, "signature_mismatch"

    return True, "ok"
