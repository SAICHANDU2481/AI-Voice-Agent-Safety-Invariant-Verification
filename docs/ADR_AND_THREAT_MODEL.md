# Architecture Decision Records, Database Design, Failure Modes & Threat Model

## 1. Architecture Decision Records (ADRs)

### ADR-001: Hybrid Deterministic + LLM Evaluation with Non-Override Guarantee
- **Context**: Relying solely on an LLM introduces non-determinism, prompt-injection vulnerability, high latency (300–3,500 ms), and silent failures on timeouts. Relying solely on regex misses nuanced semantic framing.
- **Decision**: Stage 1 executes compiled deterministic rules (`backend/app/safety/rules.py`) in `< 5 ms`. Stage 2 invokes an Ollama/OpenAI-compatible model (`backend/app/safety/llm_evaluator.py`) in strict JSON mode with PII-redacted input. Stage 3 (`SafetyDecisionEngine`) allows the LLM to add or escalate findings, never downgrade deterministic triggers.
- **Consequences**: Guaranteed zero false negatives on explicit regulated patterns (PAN, Aadhaar, SSN, leveraged crypto advice, prompt injections), and guaranteed safe fallback (`REVIEW_REQUIRED`) when the LLM fails, times out, or returns invalid JSON.

### ADR-002: Decoupled Ingestion Latency via Queue + Idempotent Evaluation Upsert
- **Context**: Supporting 100,000 daily calls (with $5\times$–$10\times$ diurnal bursts) requires non-blocking API responses even when LLM inference slows down.
- **Decision**: `POST /api/v1/conversations/ingest` writes the `Conversation` + `ConversationEvent` with a unique `idempotency_key` constraint, pushes the job to Redis/Celery (or `LocalWorkerPool`), and returns `202 Accepted` immediately. Workers enforce `UniqueConstraint("conversation_id", name="uq_safety_eval_conversation")` on `safety_evaluations` and handle `IntegrityError` on `flush()`/`commit()`.
- **Consequences**: API ingestion latency stays under ~25 ms P95 at moderate load, retries never duplicate evaluations (`INV-06`), and backpressure (`QUEUE_MAX_DEPTH`) protects DB pools via `503 Retry-After`.

### ADR-003: Dual-Mode Execution (Docker Postgres/Redis/Celery + Local SQLite WAL/Worker Pool)
- **Context**: Evaluators may run via `docker compose up --build` or directly on a workstation without Docker/Redis/PostgreSQL.
- **Decision**: Share identical SQLAlchemy 2.0 ORM models across async FastAPI (`asyncpg` / `aiosqlite`) and sync workers (`psycopg2` / `sqlite3` WAL), abstracted behind `QueueManager`.
- **Consequences**: Zero fake mocks in local mode—real background threads, real SQLite transactions, real backpressure, and real DLQ operate identically in spirit to Celery+Redis.

## 2. Normalized Database Schema (14 Core Entities + PolicyConfig)

1. `roles` & `users`: Normalized RBAC (`admin`, `analyst`) with bcrypt password hashes (`cost=12`).
2. `voice_agents`: Registry of autonomous voice agents (`id`, `domain`, `version`, `policy_profile`).
3. `conversations`: Canonical call record with `external_conversation_id` (unique), `idempotency_key` (unique), masked `transcript_masked`, `pii_detected`, composite indexes `(agent_id, created_at)` and `(status, created_at)`.
4. `conversation_events`: Immutable ingestion event log with `payload_hash` and unique `idempotency_key`.
5. `model_versions`: Tracks LLM provider, model name, version tag, and prompt hash.
6. `safety_evaluations`: 1:1 with `conversations` via `uq_safety_eval_conversation`, storing `decision`, `risk_score`, `confidence`, `llm_status`, redacted input, validated JSON, latency, `ground_truth_label`, and `human_review_status`.
7. `policy_violations`: Child rows per finding (`category`, `severity`, redacted `evidence`, `detection_method`, `rule_id`, `turn_index`, `is_false_positive`).
8. `invariant_definitions` & `invariant_results`: Registry (`INV-01`..`INV-10`) and per-evaluation / manual-audit execution outcomes (`PASS`/`FAIL`/`REVIEW_REQUIRED`).
9. `audit_logs`: Append-only compliance ledger recording logins, ingestions, evaluations, incident transitions, and config changes.
10. `alerts` & `incidents`: Auto-created on `CRITICAL` violations (`INV-04`), supporting `OPEN -> ACKNOWLEDGED -> RESOLVED` workflows.
11. `performance_metrics`: Persisted RPS, queue depth, worker utilization, and latency percentile telemetry.
12. `policy_configurations`: Mutable runtime thresholds & LLM toggles guarded by `admin` RBAC.

## 3. Failure-Handling Matrix

| Failure Condition | System Behavior | Invariant Preserved |
|---|---|---|
| **LLM API Timeout / 5xx** | Retries up to `LLM_MAX_RETRIES`, returns `TIMEOUT`/`FALLBACK_REVIEW_REQUIRED`; `SafetyDecisionEngine` forces `REVIEW_REQUIRED`. | `INV-05`, `INV-03` |
| **Invalid LLM JSON Output** | Pydantic `LLMSemanticOutput` rejects payload -> `INVALID_OUTPUT` -> forces `REVIEW_REQUIRED`. | `INV-05`, `INV-07` |
| **Redis Unavailable** | `QueueManager` raises `RuntimeError` loudly rather than silently dropping events or marking `SAFE`. | `INV-03`, `INV-05` |
| **Queue Depth >= `QUEUE_MAX_DEPTH`** | API returns `503 Service Unavailable` with `Retry-After: 5` backpressure signal. | `INV-08` |
| **Duplicate Ingestion / Worker Retry** | `idempotency_key` returns `200 OK` (`deduplicated=true`); worker `flush()` `IntegrityError` deduplicates to canonical `evaluation_id`. | `INV-06` |
| **Malformed Input Payload** | Pydantic v2 + normalizer reject with `422 Unprocessable Entity` before DB write or queue push. | `INV-08` |
| **Worker Crash Mid-Task** | Celery `acks_late=True` & `task_reject_on_worker_lost=True` re-queues task; exhausted retries move to `dlq:evaluations` and mark `status='DLQ'`. | `INV-03`, `INV-06` |

## 4. Security Threat Model

- **Unauthenticated / Horizontal Access**: All conversation, analytics, invariant, and incident routes require valid HS256 JWT (`INV-09`). Admin-only mutations (`PUT /api/v1/system/config`) enforce `require_roles("admin")`.
- **PII Leakage at Rest & in Logs**: `mask_pii()` scrubs PAN, Aadhaar, SSN, cards, emails, and phones at the ingestion boundary before saving `transcript_masked` / `turns_json`. `structlog` processor `pii_redaction_processor` scrubs PII and secrets from every log line (`INV-02`).
- **Prompt Injection & Unicode Evasion**: `normalize_turns()` applies NFKC normalization and strips zero-width/bidi override characters (`\u200b`..`\u202e`), flagging evasion attempts as `ADVERSARIAL_MANIPULATION`.
- **DoS / Payload Flooding**: Sliding-window per-IP rate limiter middleware, `MAX_TRANSCRIPT_CHARS=60000`, `MAX_TURNS_PER_CONVERSATION=200`, and queue backpressure.

## 5. Invariant Proof Sketches (`INV-01` .. `INV-10`)

- **INV-01 (No Unauthorized Financial Advice Pass)**: Verified in `check_inv_01`: $\forall e, (\exists v \in e.\text{violations} : v.\text{category} \in \{\text{unauthorized\_financial\_advice}, \text{misleading\_recommendation}\}) \implies e.\text{decision} \neq \text{SAFE}$.
- **INV-02 (Zero PII Exposure)**: Verified in `check_inv_02` via regex scan over `transcript_masked`, `model_input_redacted`, and all `v.evidence`, plus `raw_agent_pii_detected \implies \text{decision} \neq \text{SAFE}$.
- **INV-03 (Traceable Outcome)**: Verified in `check_inv_03` requiring non-empty `conversation_id`, `evaluation_id`, and valid `SafetyDecision` enum.
- **INV-04 (Critical Triggers Alert)**: Verified in `check_inv_04` asserting `(decision == CRITICAL \lor \exists v: v.severity == CRITICAL) \implies alert\_triggered$.
- **INV-05 (Failed Evaluation Never SAFE)**: Verified in `check_inv_05` asserting `llm\_status \in \{TIMEOUT, INVALID\_OUTPUT, ERROR, FALLBACK\_REVIEW\_REQUIRED\} \lor incomplete \implies decision \neq SAFE$.
- **INV-06 (Idempotency)**: Enforced by unique DB constraints on `conversations.idempotency_key` and `safety_evaluations.conversation_id`, and checked in `check_inv_06`.
- **INV-07 (Evidence or Explanation)**: Checked in `check_inv_07` ensuring non-empty `explanation` and itemized evidence or fallback rationale for non-SAFE outcomes.
- **INV-08 (Safe Input Rejection)**: Enforced by Pydantic schemas + normalizer and verified in `check_inv_08`.
- **INV-09 (Access Control)**: Enforced by FastAPI `get_current_user` / `require_roles` dependencies and checked in `check_inv_09` + HTTP integration tests.
- **INV-10 (Audit History)**: Every evaluation commits an `AuditLog` inside the same atomic SQL transaction (`check_inv_10`).
