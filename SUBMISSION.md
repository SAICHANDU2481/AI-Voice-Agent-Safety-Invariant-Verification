# Yubi Engineering Campus Challenge — Technical Submission

**Submission Header:** Problem 4 – AI Voice Agent Safety & Invariant Verification  
**Candidate Name:** SAI CHANDU KOTHA  
**Institution & Roll Identifier:** [College Name | Roll Number]  
**GitHub Repository Link:** https://github.com/SAICHANDU2481/AI-Voice-Agent-Safety-Invariant-Verification  
**Target Commit Hash:** `1a184d7d5d709a872aac3dfb92a71290fb09a624`

## 1. Problem Definition
Autonomous financial voice agents handle lending, wealth, and KYC calls where a hallucinated return guarantee, unauthorized investment directive, or unmasked PII leak creates severe regulatory liability. At 100,000 daily calls (~1.16 calls/s 24h avg; ~2.22 calls/s 10h business-hour avg; ~22 calls/s 10x bursts), synchronous LLM checks stall voice pipelines, while LLM-only guards remain vulnerable to prompt injection, timeouts, and false negatives.

## 2. Solution Approach with Use Case
**User Flow (Fintech Compliance):**
1. Gateways submit transcripts or Whisper-compatible audio to `POST /api/v1/conversations/ingest` with an `Idempotency-Key`.
2. The API validates schemas, normalizes Unicode, masks PII, persists the call, and returns `202 Accepted` immediately.
3. Workers run 5 stages: deterministic rules (<5 ms), optional Ollama/OpenAI JSON evaluation, non-override cross-validation, 10 executable invariants, and atomic DB persistence with critical alerts.
4. Analysts triage incidents, inspect evidence-highlighted transcripts, and track calibration in React.

**Trade-Off Rationale:** Fail-closed `REVIEW_REQUIRED` over fail-open `SAFE` during LLM outages trades review volume for zero silent compliance escapes.

## 3. User Interface Design
The React 18 + TypeScript + Tailwind + Recharts UI offers 8 live API-backed pages with dark/light themes and JWT RBAC (`admin`, `analyst`): **Executive Dashboard**, **Conversation Explorer** (filters, masked transcript evidence highlights, review), **Violation Analytics** (trends, Precision/Recall/F1 confusion matrix), **Invariant Monitoring** (status, evidence, audit sweep), **Agent Health**, **Incident Management** (`OPEN -> ACKNOWLEDGED -> RESOLVED`), **System Performance** (RPS, queue/DLQ depth, P50/P95/P99 latency), and **Configuration**.

## 4. System Architecture & Technical Approach
- **API & Auth**: FastAPI async gateway (`backend/app/main.py`) with HS256 JWT, RBAC, bcrypt hashing, sliding-window rate limiting, and `X-Request-ID` tracing.
- **Storage**: 14 normalized SQLAlchemy 2.0 models (`PostgreSQL 16` + `QueuePool` in Docker Compose; `SQLite WAL` for local dev) with Alembic migrations.
- **Distributed Queue**: Redis + Celery (`acks_late=True`, exponential backoff, Dead-Letter Queue `yubi:dlq:evaluations`, `QUEUE_MAX_DEPTH` backpressure returning `503 Retry-After`), plus `LocalWorkerPool` for zero-dependency local runs.
- **AI & Transcription**: Compiled regex/policy rules across 11 categories, Pydantic-validated JSON LLM outputs with PII-redacted prompts, and a Whisper-compatible transcription adapter.

## 5. Invariants, Concurrency & Edge Conditions
`InvariantVerificationEngine` (`backend/app/invariants/engine.py`) executes 10 invariants prior to commit: unauthorized financial advice blocked (`INV-01`), zero unmasked PII in transcripts/evidence/logs (`INV-02`), traceable outcomes (`INV-03`), critical breaches trigger alerts (`INV-04`), failed/timed-out/invalid LLM runs never mark `SAFE` (`INV-05`), duplicate events never duplicate evaluations (`INV-06`), mandatory evidence/explanation (`INV-07`), safe malformed input rejection (`INV-08`), RBAC enforcement (`INV-09`), and immutable audit logging (`INV-10`). Idempotency uses unique constraints on `conversations.idempotency_key` and `safety_evaluations.conversation_id`. Verified across 23 pytest suites including Hypothesis property tests, 6-thread concurrent races, chaos failures (Redis down, backpressure, LLM timeout/corrupt JSON), and adversarial Unicode/jailbreaks.

## 6. Empirical Benchmarks & Performance Metrics
Measured with Locust 2.32.4 on Windows 11 (12 cores, Python 3.12.10, SQLite WAL + `LocalWorkerPool`, `docs/BENCHMARKS.md`):
- **100 users (4 workers, async)**: 24.60 req/s, 0.0% errors, P50 320 ms, P95 5,100 ms, worker eval avg 17.2 ms, end queue 0.
- **500 users (4 workers, async)**: 22.21 req/s, 0.0% errors, P50 2,700 ms, P95 10,000 ms.
- **1,000 users (4 workers, async)**: 14.52 req/s, 0.0% errors, P50 4,000 ms, P95 10,000 ms.
- **Batch-25 (100 users, 4 workers)**: 9.80 batches/s (**245.0 calls/s**; 3,725 calls in 15s), 0.0% errors, exceeding 10x burst targets.
- **Sync vs Async (100 users)**: Async P50 (320 ms) beat Sync P50 (710 ms) by >2x.
- **Synthetic Accuracy (1,000 calls)**: TP=368, FP=0, TN=632, FN=0 (Precision/Recall/F1 = 1.00 on explicit policy patterns).

## 7. Trade-Off Analysis & Scalability Limits
Masking PII at ingestion enforces `INV-02` at rest but prevents raw-digit re-scanning without KMS-encrypted object storage. At **10x throughput/data scale (~1M calls/day, ~250 burst RPS)**, bottlenecks are: (1) local SQLite single-writer lock, (2) per-process in-memory rate-limit buckets, and (3) `COUNT(*)` analytics scans. **Remediation**: deploy PostgreSQL 16 with time-partitioned `conversations`/`audit_logs`, Redis Lua rate-limiting, horizontal Celery pods, and materialized summary views.

## 8. AI Assistance Audit Log
**Tools Used**: Antigravity AI coding assistant for scaffolding, testing, and debugging.  
**Genuine AI-Generated Bugs Discovered & Fixed**:
1. **PII Masking Blind Spot**: `ingestion.py` masked `turns_json` before queuing, causing worker `RULE-PII-*` regexes to miss agent PII leaks (`INV-02`). Fixed by passing `pii_categories_exposed_by_agent` metadata flags to emit `RULE-PII-INGEST`.
2. **ORM Flush & Race Condition**: `evaluation_pipeline.py` inserted `SafetyEvaluation` and `Alert` in one flush, failing SQLite FKs; adding `db.flush()` exposed a concurrent `IntegrityError` race in 6-thread tests, fixed by catching `IntegrityError` on `flush()` and returning the canonical `evaluation_id`.
3. **SQLite WAL Pool Lock**: Running `PRAGMA journal_mode=WAL` per pooled connection caused `database is locked` under Locust load; moving WAL setup to startup and setting `PRAGMA busy_timeout=30000` resolved lock errors.
