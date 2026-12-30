"""Structured before/after JSON diff generator with sensitive field masking."""

from __future__ import annotations

import re
from typing import Any

REDACTED_PLACEHOLDER = "[REDACTED]"

SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "bearer",
    "private_key",
    "client_secret",
    "access_key",
    "session_key",
    "credential",
    "ssn",
    "social_security",
    "card_number",
    "credit_card",
    "cvv",
    "pin",
)

_BEARER_VALUE_RE = re.compile(r"^\s*Bearer\s+\S+", re.IGNORECASE)
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
_KEY_SPLIT_RE = re.compile(r"[^a-z0-9]+")


def _is_sensitive_key(path: str) -> bool:
    """Detect whether a dotted/indexed JSON path refers to a sensitive attribute."""
    if not path:
        return False
    leaf = path.rsplit(".", 1)[-1].split("[", 1)[0].lower()
    normalized = leaf.replace("-", "_")
    if any(token in normalized for token in SENSITIVE_KEY_TOKENS):
        return True
    parts = set(_KEY_SPLIT_RE.split(normalized))
    return bool(parts & {"key", "auth", "pwd"})


def _is_sensitive_value(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    return bool(_BEARER_VALUE_RE.match(value) or _PRIVATE_KEY_RE.search(value))


def mask_sensitive_value(path: str, value: Any) -> tuple[Any, bool]:
    """Return ``(display_value, was_redacted)`` without mutating the original payload."""
    if value is None:
        return None, False
    if _is_sensitive_key(path) or _is_sensitive_value(value):
        return REDACTED_PLACEHOLDER, True
    if isinstance(value, dict):
        redacted_any = False
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            child_path = f"{path}.{k}" if path else str(k)
            sanitized_val, child_redacted = mask_sensitive_value(child_path, v)
            sanitized[k] = sanitized_val
            redacted_any = redacted_any or child_redacted
        return sanitized, redacted_any
    if isinstance(value, list):
        redacted_any = False
        sanitized_list: list[Any] = []
        for idx, item in enumerate(value):
            child_path = f"{path}[{idx}]"
            sanitized_item, child_redacted = mask_sensitive_value(child_path, item)
            sanitized_list.append(sanitized_item)
            redacted_any = redacted_any or child_redacted
        return sanitized_list, redacted_any
    return value, False


def _walk_diff(
    before: Any,
    after: Any,
    path: str,
    entries: list[dict[str, Any]],
) -> None:
    if type(before) is dict and type(after) is dict:
        for key in sorted(set(before.keys()) | set(after.keys())):
            child_path = f"{path}.{key}" if path else str(key)
            if key not in before:
                masked_after, redacted = mask_sensitive_value(child_path, after[key])
                entries.append(
                    {
                        "path": child_path,
                        "change_type": "added",
                        "before": None,
                        "after": masked_after,
                        "redacted": redacted,
                    }
                )
            elif key not in after:
                masked_before, redacted = mask_sensitive_value(child_path, before[key])
                entries.append(
                    {
                        "path": child_path,
                        "change_type": "removed",
                        "before": masked_before,
                        "after": None,
                        "redacted": redacted,
                    }
                )
            else:
                _walk_diff(before[key], after[key], child_path, entries)
        return

    if type(before) is list and type(after) is list:
        max_len = max(len(before), len(after))
        for idx in range(max_len):
            child_path = f"{path}[{idx}]"
            if idx >= len(before):
                masked_after, redacted = mask_sensitive_value(child_path, after[idx])
                entries.append(
                    {
                        "path": child_path,
                        "change_type": "added",
                        "before": None,
                        "after": masked_after,
                        "redacted": redacted,
                    }
                )
            elif idx >= len(after):
                masked_before, redacted = mask_sensitive_value(child_path, before[idx])
                entries.append(
                    {
                        "path": child_path,
                        "change_type": "removed",
                        "before": masked_before,
                        "after": None,
                        "redacted": redacted,
                    }
                )
            else:
                _walk_diff(before[idx], after[idx], child_path, entries)
        return

    if before != after or type(before) is not type(after):
        masked_before, red_before = mask_sensitive_value(path, before)
        masked_after, red_after = mask_sensitive_value(path, after)
        entries.append(
            {
                "path": path or "$",
                "change_type": "modified",
                "before": masked_before,
                "after": masked_after,
                "redacted": red_before or red_after,
            }
        )


def diff_payloads(
    before_payload: dict[str, Any] | None,
    after_payload: dict[str, Any] | None,
) -> dict[str, Any]:
    """Generate a structured, secret-safe diff summary for operator triage."""
    entries: list[dict[str, Any]] = []
    _walk_diff(before_payload or {}, after_payload or {}, "", entries)

    added_count = sum(1 for e in entries if e["change_type"] == "added")
    removed_count = sum(1 for e in entries if e["change_type"] == "removed")
    modified_count = sum(1 for e in entries if e["change_type"] == "modified")
    redacted_count = sum(1 for e in entries if e["redacted"])

    return {
        "added_count": added_count,
        "removed_count": removed_count,
        "modified_count": modified_count,
        "redacted_count": redacted_count,
        "total_changes": len(entries),
        "entries": entries,
    }
