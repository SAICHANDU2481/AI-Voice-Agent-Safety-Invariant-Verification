# Yubi Engineering Campus Challenge — Submission

**Project**: AI Voice Agent Safety & Invariant Verification Platform  
**Problem Statement**: 4 — Continuous Validation Framework at 100,000 Daily Calls  
**Implementation Commit SHA**: `1c31cb3377029cfc589ec4e80cb1d7b946f0ba80`

## 1. Problem Definition
Autonomous financial voice agents handle lending, wealth, and KYC calls where a single hallucinated return guarantee, unauthorized investment directive, or unmasked PII leak creates severe regulatory risk. At 100,000 daily calls (~1.16 calls/s 24h avg; ~2.22 calls/s 10h business-hour avg; ~22 calls/s 10x bursts), synchronous LLM checks stall voice pipelines, while LLM-only guards remain vulnerable to prompt injection, timeouts, and false negatives.

## 2. Solution Approach & Use Case
We built a decoupled, hybrid safety observability and deterministic invariant verification platform for fintech voice operations (wealth advisory, credit origination, KYC, collections). Calls enter a FastAPI gateway, undergo Unicode normalization and PII masking at ingestion, and queue asynchronously to distributed workers running a five-stage pipeline: (1) sub-5ms deterministic policy/PII/injection rules, (2) optional Ollama/OpenAI-compatible JSON semantic evaluation, (3) non-override cross-validation with fail-closed `REVIEW_REQUIRED` fallback, (4) executable checks against 10 formal invariants (`INV-01`..`INV-10`), and (5) atomic audit persistence with critical incident creation.

## 3. User Interface Design
The React 18 + TypeScript + Tailwind + Recharts console provides 8 live API-backed pages with dark/light themes and JWT RBAC (`admin`, `analyst`): **Executive Dashboard** (KPIs, top categories, invariant posture), **Conversation Explorer** (filters, masked transcript viewer with evidence highlighting, human review), **Violation Analytics** (category/severity/trend charts, confidence buckets, Precision/Recall/F1 confusion matrix), **Invariant Monitoring** (live status, evidence, on-demand audit sweep), **Agent Health**, **Incident Management** (`OPEN -> ACKNOWLEDGED -> RESOLVED` triage), **System Performance** (RPS, queue/DLQ depth, worker utilization, P50/P95/P99 latency), and **Configuration**.

## 4. System Architecture & Technical Approach
- **API & Auth**: FastAPI gateway (`backend/app/main.py`) with HS256 JWT, RBAC, bcrypt hashing, sliding-window rate limiting, and `X-Request-ID` tracing.
- **Storage**: 14 normalized SQLAlchemy 2.0 models (`PostgreSQL 16` + `QueuePool` in Docker Compose; `SQLite WAL` for zero-dependency local dev) with Alembic migrations.
- **Distributed Queue**: Redis + Celery (`acks_late=True`, exponential backoff, Dead-Letter Queue `yubi:dlq:evaluations`, `QUEUE_MAX_DEPTH` backpressure returning `503 Retry-After`), plus a multi-threaded `LocalWorkerPool`.
- **AI & Transcription**: Compiled deterministic rules across 11 categories, Pydantic-validated JSON LLM outputs with PII-redacted prompts, and a Whisper-compatible transcription adapter.

## 5. Invariants, Concurrency & Edge Conditions
`InvariantVerificationEngine` (`backend/app/invariants/engine.py`) executes 10 invariants prior to commit: unauthorized financial advice blocked (`INV-01`), zero unmasked PII in transcripts/evidence/logs (`INV-02`), traceable outcomes (`INV-03`), critical breaches trigger alerts (`INV-04`), failed/timed-out/invalid LLM runs never mark `SAFE` (`INV-05`), duplicate events never duplicate evaluations (`INV-06`), mandatory evidence/explanation (`INV-07`), safe malformed input rejection (`INV-08`), RBAC enforcement (`INV-09`), and immutable audit logging (`INV-10`). Idempotency uses unique constraints on `conversations.idempotency_key` and `safety_evaluations.conversation_id`. Verified across 23 pytest suites including Hypothesis property tests, 6-thread concurrent evaluation races, chaos failures (Redis down, backpressure, LLM timeout/corrupt JSON), and adversarial Unicode/jailbreaks.

## 6. Empirical Benchmarks & Performance Metrics
Measured with Locust 2.32.4 against local SQLite WAL + `LocalWorkerPool` (`docs/BENCHMARKS.md`):
- **100 users (4 workers, async)**: 24.60 req/s, 0.0% errors, P50 320 ms, P95 5,100 ms, worker eval avg 17.2 ms, end queue 0.
- **500 users (4 workers, async)**: 22.21 req/s, 0.0% errors, P50 2,700 ms, P95 10,000 ms.
- **1,000 users (4 workers, async)**: 14.52 req/s, 0.0% errors, P50 4,000 ms, P95 10,000 ms.
- **Batch-25 (100 users, 4 workers)**: 9.80 batches/s (**245.0 calls/s**; 3,725 calls in 15s), 0.0% errors, exceeding 10x burst targets.
- **Sync vs Async (100 users)**: Async P50 (320 ms) beat Sync P50 (710 ms) by >2x even with 14 ms deterministic rules.
- **Synthetic Accuracy (1,000 calls)**: TP=368, FP=0, TN=632, FN=0 (Precision/Recall/F1 = 1.00 on explicit policy patterns).

## 7. Trade-Off Analysis & Scalability Limits
Masking PII at ingestion enforces `INV-02` at rest but prevents retrospective raw-digit re-scanning without encrypted object storage. Fail-closed `REVIEW_REQUIRED` eliminates silent LLM-outage false negatives at the cost of human triage volume. Local SQLite WAL serializes writes, explaining tail latency at 500–1,000 users; production `docker-compose.yml` scales horizontally via PostgreSQL row-level locking and Celery worker pools.

## 8. AI Assistance Audit Log
**Tools Used**: Antigravity AI coding assistant for scaffolding, testing, and debugging.  
**Genuine AI-Generated Bugs Discovered & Fixed**:
1. **PII Masking Blind Spot**: `ingestion.py` masked `turns_json` before queuing, causing worker `RULE-PII-*` regexes to miss agent PII leaks (`INV-02`). Fixed by passing `pii_categories_exposed_by_agent` metadata flags to emit `RULE-PII-INGEST`.
2. **ORM Flush & Race Condition**: `evaluation_pipeline.py` inserted `SafetyEvaluation` and `Alert` in one flush, failing SQLite FKs; adding `db.flush()` exposed a concurrent `IntegrityError` race in 6-thread tests, fixed by catching `IntegrityError` on `flush()` and returning the canonical `evaluation_id`.
3. **SQLite WAL Pool Lock**: Running `PRAGMA journal_mode=WAL` per pooled connection caused `database is locked` under Locust load; moving WAL setup to startup and setting `PRAGMA busy_timeout=30000` resolved lock errors.
