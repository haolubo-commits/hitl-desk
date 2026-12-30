"""Deterministic risk scorer mapping agent actions to quorum, SLA, and escalation tiers."""

from __future__ import annotations

from dataclasses import dataclass

from app.models.approval import RiskTier

# Ordered keyword weights for deterministic action classification.
CRITICAL_KEYWORDS: tuple[str, ...] = (
    "drop",
    "truncate",
    "delete",
    "destroy",
    "terminate",
    "wipe",
    "wire",
    "payout",
    "iam",
    "root",
)
HIGH_KEYWORDS: tuple[str, ...] = (
    "refund",
    "charge",
    "transfer",
    "migrate",
    "grant",
    "revoke",
    "secret",
    "rotate",
    "deploy",
    "rollback",
)
LOW_KEYWORDS: tuple[str, ...] = (
    "read",
    "get",
    "list",
    "fetch",
    "describe",
    "preview",
    "dry_run",
    "dry-run",
)

TIER_ROUTING: dict[RiskTier, tuple[int, int, int, str, bool]] = {
    # RiskTier: (required_approvals, sla_seconds, escalation_tier, assigned_group, auto_expire)
    RiskTier.LOW: (1, 14400, 0, "oncall-reviewers", True),
    RiskTier.MEDIUM: (1, 3600, 1, "service-owners", True),
    RiskTier.HIGH: (1, 1800, 2, "senior-oncall", True),
    RiskTier.CRITICAL: (2, 900, 3, "security-leadership", True),
}

RISK_TIER_ORDER: dict[RiskTier, int] = {
    RiskTier.LOW: 0,
    RiskTier.MEDIUM: 1,
    RiskTier.HIGH: 2,
    RiskTier.CRITICAL: 3,
}


@dataclass(frozen=True)
class RiskInput:
    """Normalized signals inspected by the deterministic risk router."""

    action_type: str
    environment: str = "production"
    monetary_amount_usd: float | None = None
    affected_rows: int | None = None
    is_irreversible: bool = False
    modifies_privileges: bool = False
    sla_seconds_override: int | None = None
    min_risk_tier: RiskTier | None = None
    assigned_group_override: str | None = None


@dataclass(frozen=True)
class RiskAssessment:
    """Deterministic routing outcome stored on the approval request."""

    risk_score: float
    risk_tier: RiskTier
    required_approvals: int
    sla_seconds: int
    escalation_tier: int
    assigned_group: str
    auto_expire: bool
    factors: tuple[str, ...]


def _score_to_tier(score: float) -> RiskTier:
    if score >= 0.75:
        return RiskTier.CRITICAL
    if score >= 0.50:
        return RiskTier.HIGH
    if score >= 0.25:
        return RiskTier.MEDIUM
    return RiskTier.LOW


def assess_risk(signals: RiskInput) -> RiskAssessment:
    """Compute a deterministic risk score (0.0-1.0) and map it to governance defaults."""
    score = 0.0
    factors: list[str] = []

    action_norm = signals.action_type.strip().lower()
    env_norm = signals.environment.strip().lower()

    # 1. Action category severity
    if any(kw in action_norm for kw in CRITICAL_KEYWORDS):
        score += 0.35
        factors.append("action:critical_category")
    elif any(kw in action_norm for kw in HIGH_KEYWORDS):
        score += 0.22
        factors.append("action:high_category")
    elif any(kw in action_norm for kw in LOW_KEYWORDS):
        score += 0.03
        factors.append("action:read_only_category")
    else:
        score += 0.12
        factors.append("action:standard_mutation")

    # 2. Target environment exposure
    if env_norm in {"prod", "production", "live"}:
        score += 0.25
        factors.append("env:production")
    elif env_norm in {"stage", "staging", "preprod", "uat"}:
        score += 0.10
        factors.append("env:staging")
    else:
        score += 0.02
        factors.append("env:non_production")

    # 3. Monetary blast radius
    amount = signals.monetary_amount_usd or 0.0
    if amount >= 100_000:
        score += 0.35
        factors.append("amount:>=100k")
    elif amount >= 10_000:
        score += 0.25
        factors.append("amount:>=10k")
    elif amount >= 1_000:
        score += 0.15
        factors.append("amount:>=1k")
    elif amount > 0:
        score += 0.05
        factors.append("amount:>0")

    # 4. Data blast radius (affected rows / resources)
    rows = signals.affected_rows or 0
    if rows >= 10_000:
        score += 0.25
        factors.append("rows:>=10k")
    elif rows >= 1_000:
        score += 0.18
        factors.append("rows:>=1k")
    elif rows >= 100:
        score += 0.10
        factors.append("rows:>=100")
    elif rows > 0:
        score += 0.02
        factors.append("rows:>0")

    # 5. Structural danger flags
    if signals.is_irreversible:
        score += 0.15
        factors.append("flag:irreversible")
    if signals.modifies_privileges:
        score += 0.18
        factors.append("flag:modifies_privileges")

    bounded_score = round(min(1.0, max(0.0, score)), 4)
    tier = _score_to_tier(bounded_score)

    # Apply policy floor if stricter than computed score.
    if signals.min_risk_tier and RISK_TIER_ORDER[signals.min_risk_tier] > RISK_TIER_ORDER[tier]:
        tier = signals.min_risk_tier
        factors.append(f"policy:floor_{tier.value.lower()}")

    required_approvals, default_sla, escalation_tier, default_group, auto_expire = TIER_ROUTING[tier]
    sla_seconds = signals.sla_seconds_override if signals.sla_seconds_override else default_sla
    assigned_group = signals.assigned_group_override or default_group

    return RiskAssessment(
        risk_score=bounded_score,
        risk_tier=tier,
        required_approvals=required_approvals,
        sla_seconds=sla_seconds,
        escalation_tier=escalation_tier,
        assigned_group=assigned_group,
        auto_expire=auto_expire,
        factors=tuple(factors),
    )
