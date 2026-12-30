# HitlDesk (`hitl-desk`)

**Durable Human-in-the-Loop Approval Queue, Risk Escalation & Agent Resume Engine**

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![SQLAlchemy 2.0](https://img.shields.io/badge/SQLAlchemy-2.0_async-D71F00)](https://www.sqlalchemy.org/)
[![Pydantic v2](https://img.shields.io/badge/Pydantic-v2-E92063?logo=pydantic&logoColor=white)](https://docs.pydantic.dev/)
[![React 18](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

> **Stop trusting fragile in-memory `input()` pauses and fire-and-forget webhooks in front of production agents.**
> HitlDesk is a drop-in, database-backed approval queue and resume engine that wraps `LangGraph` interrupts, Temporal workflows, and autonomous SaaS/DevOps agents with strict state transitions, optimistic locking, quorum enforcement, risk-based escalation, and cryptographically signed resume callbacks.

---

## Why HitlDesk? Blast-Radius Incidents Prevented

Ad-hoc HITL loops fail in predictable, expensive ways when moved beyond demos. HitlDesk removes those failure modes by design:

| Production Failure Mode | What Breaks in Ad-Hoc HITL | How HitlDesk Prevents It |
| :--- | :--- | :--- |
| **Duplicate execution** | Agent retry or double-click emits two approvals and triggers the destructive refund/delete twice | Mandatory unique `idempotency_key` on requests plus **optimistic locking (`version`)** on every state mutation |
| **Stale approvals** | An operator clicks "Approve" on a 3-day-old deploy after the target environment drifted | Mandatory SLA `expires_at` enforced in the state machine; expired requests transition strictly to terminal `EXPIRED` |
| **Self-approval abuse** | The same identity (or service account) submits and approves a high-risk production action | Separation-of-duties (`enforce_sod`) blocks `requester_id == approver_id` and counts **distinct** approvers only for `quorum` |
| **Single-reviewer catastrophe** | One tired on-call engineer approves a `$250k` wire transfer or production table drop | Deterministic **risk router** (`0.0–1.0`) escalates critical actions to `CRITICAL` with **2-of-N quorum** and tighter SLAs |
| **Dropped or spoofed callbacks** | Agent pod restarts during callback delivery or an attacker replays an old approval webhook | **HMAC-SHA256 signed envelopes** with timestamp replay window, exponential backoff + full jitter, and Dead-Letter Queue (DLQ) tracking |
| **Blind operator triage** | Reviewers approve raw JSON blobs without spotting mutated secrets or unintended field drops | Structured **`before` vs `after` JSON diff** with automatic sensitive-key redaction |

---

## Approval State Machine

Every approval request moves through a strict finite-state machine validated by `app.services.state_machine`. Terminal states (`APPROVED`, `REJECTED`, `EXPIRED`, `CANCELLED`) reject all further transitions.

```mermaid
stateDiagram-v2
    [*] --> PENDING: request created\n(idempotency_key + risk score)

    PENDING --> PENDING: partial quorum vote\n(version + 1)
    PENDING --> ESCALATED: risk escalation /\nSLA warning / manual escalate
    PENDING --> APPROVED: quorum met\n(distinct approvers, SoD ok)
    PENDING --> REJECTED: reviewer denies\n(with reason)
    PENDING --> EXPIRED: SLA deadline reached
    PENDING --> CANCELLED: requester / system cancels

    ESCALATED --> ESCALATED: partial quorum vote\n(version + 1)
    ESCALATED --> APPROVED: escalated quorum met\n(distinct approvers, SoD ok)
    ESCALATED --> REJECTED: reviewer denies
    ESCALATED --> EXPIRED: SLA deadline reached
    ESCALATED --> CANCELLED: requester / system cancels

    APPROVED --> [*]: signed callback dispatched
    REJECTED --> [*]: signed callback dispatched
    EXPIRED --> [*]: signed timeout callback
    CANCELLED --> [*]: terminal audit record
```

---

## Architecture Overview

```mermaid
flowchart LR
    subgraph Agents["Autonomous Agents & Workflows"]
        LG["LangGraph Interrupt"]
        TM["Temporal Activity"]
        OPS["DevOps / SaaS Agent"]
    end

    subgraph Core["HitlDesk Control Plane (FastAPI + SQLAlchemy 2.0)"]
        API["Approval API & Idempotency Guard\n(Day 2)"]
        RR["Risk Router\n0.0 - 1.0 Scoring"]
        DIFF["Payload Diff Engine\nBefore/After + Redaction"]
        FSM["Strict FSM Engine\nSoD + Quorum + Version Lock"]
        SIGN["HMAC-SHA256 Signer\nBackoff + Jitter + DLQ"]
    end

    subgraph Store["Durable Storage"]
        PG[("PostgreSQL 16\napprovals, decisions,\npolicies, callback_deliveries")]
    end

    subgraph Operators["Operator Experience"]
        WS["WebSocket Stream\n(Day 2)"]
        UI["React 18 Triage Cockpit\n(Day 3)"]
    end

    LG & TM & OPS -->|"POST /v1/approvals\nIdempotency-Key"| API
    API --> RR
    API --> DIFF
    API --> FSM
    FSM <--> PG
    PG --> WS --> UI
    UI -->|"Approve / Reject / Escalate"| API
    FSM -->|"Terminal Event"| SIGN
    SIGN -->|"X-HitlDesk-Signature\nX-HitlDesk-Timestamp"| LG & TM & OPS
```

---

## Drop-In Integration (LangGraph & Any HTTP Agent)

### 1. Enqueue an Approval from a LangGraph Node (or HTTP Agent)

```python
import httpx
from langgraph.types import interrupt

async def refund_customer_node(state: dict) -> dict:
    payload_after = {
        "order_id": state["order_id"],
        "refund_amount_usd": state["amount"],
        "status": "refunded",
        "environment": "production",
    }

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            "http://localhost:8000/v1/approvals",
            headers={"Idempotency-Key": f"refund:{state['order_id']}:v1"},
            json={
                "external_ref": state["thread_id"],
                "action_type": "billing.refund",
                "environment": "production",
                "requester_id": "agent:billing-bot",
                "summary": f"Refund ${state['amount']} for order {state['order_id']}",
                "before_payload": state["order_snapshot"],
                "after_payload": payload_after,
                "monetary_amount_usd": state["amount"],
                "affected_rows": 1,
                "callback_url": "https://agent.internal/webhooks/hitldesk/resume",
            },
        )
        approval = resp.json()

    # Pause graph execution until HitlDesk delivers the signed resume webhook
    decision = interrupt({"approval_id": approval["id"], "risk_tier": approval["risk_tier"]})
    return {"approval_decision": decision}
```

### 2. Verify the Signed Resume Webhook on Your Agent

HitlDesk signs every resume callback with `HMAC-SHA256(secret, f"{timestamp}.{raw_body}")` and rejects replayed payloads outside the configurable tolerance window (default `300s`).

```python
from app.core.signing import verify_signature

is_valid, reason = verify_signature(
    secret=WEBHOOK_SIGNING_SECRET,
    raw_body=await request.body(),
    signature_header=request.headers["X-HitlDesk-Signature"],
    timestamp_header=request.headers["X-HitlDesk-Timestamp"],
    tolerance_seconds=300,
)
if not is_valid:
    raise HTTPException(status_code=401, detail=f"Invalid callback signature: {reason}")
```

---

## Project Structure

```text
projects/hitl-desk/
├── README.md
├── .env.example
├── .gitignore
├── docker-compose.yml
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app/
│       ├── main.py                       # FastAPI app entrypoint & lifecycle
│       ├── core/
│       │   ├── config.py                 # Typed pydantic-settings configuration
│       │   ├── database.py               # Async SQLAlchemy 2.0 engine & session
│       │   └── signing.py                # HMAC-SHA256 signer + replay-safe verifier
│       ├── models/
│       │   ├── approval.py               # Durable request, version lock, quorum, SLA
│       │   ├── decision.py               # Immutable approver vote / audit trail
│       │   ├── policy.py                 # Configurable risk & escalation rules
│       │   └── callback_delivery.py      # Signed webhook delivery & DLQ tracker
│       ├── schemas/
│       │   ├── approval.py               # Pydantic v2 approval & diff schemas
│       │   ├── policy.py                 # Risk policy schemas
│       │   └── callback.py               # Signed callback & delivery schemas
│       ├── services/
│       │   ├── state_machine.py          # Strict FSM, SoD, quorum & version guard
│       │   ├── risk_router.py            # Deterministic risk scorer & tier mapper
│       │   ├── payload_diff.py           # Structured before/after diff + redaction
│       │   └── callback_signer.py        # Backoff+jitter, envelope & DLQ helper
│       └── routers/
│           └── health.py                 # Liveness & readiness probes
└── frontend/                             # React 18 + Vite scaffold (Day 3 cockpit)
```

---

## 3-Day Enterprise Roadmap

- [x] **Day 1 — Architecture, Durable Models & Core Engine**: Strict FSM with optimistic locking & quorum, deterministic risk router, structured `before`/`after` payload diff with secret masking, HMAC-SHA256 replay-safe webhook signer, indexed PostgreSQL models, Docker Compose, adoption-first docs.
- [ ] **Day 2 — Enterprise APIs & Drop-In Adoption**: Hardened FastAPI CRUD/decision/escalation endpoints, RBAC & API key auth, idempotent request replay, transactional outbox callback dispatcher with retries/DLQ, WebSocket live event stream, hash-chained audit verification.
- [ ] **Day 3 — Operator Cockpit UI, Benchmarks & Retrospective**: React 18 triage cockpit with live queue & visual diff inspector, comprehensive pytest integration/concurrency suite, latency & race-condition benchmarks, and production retrospective.

---

## Quickstart

### Option A: Docker Compose (Recommended)

```bash
cp .env.example .env
docker compose up --build
```

- API & OpenAPI docs: `http://localhost:8000/docs`
- Health probe: `http://localhost:8000/health`
- PostgreSQL 16: `localhost:5432` (`hitldesk`)

### Option B: Local Backend Development

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

> **Note:** On Day 1, the core engine (`state_machine`, `risk_router`, `payload_diff`, `signing`, `callback_signer`) runs completely standalone with zero external database dependency for fast unit testing and verification.

---

## Security Defaults

- **Fail-closed signature verification**: Constant-time `hmac.compare_digest` with strict timestamp skew checks.
- **No silent secret leaks**: Payload diff masks keys matching `password`, `secret`, `token`, `api_key`, `authorization`, `private_key`, `ssn`, `card_number`, and related patterns.
- **Strict idempotency & concurrency**: Unique database constraint on `idempotency_key` and optimistic `version` checks prevent double-approval races.
- **Separation of duties enabled by default**: `enforce_sod=True` ensures requesters cannot approve their own actions.
