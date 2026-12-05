# System Architecture — AI Voice Agent Safety & Invariant Verification Platform

## 1. Workload & Throughput Math (100,000 Daily Calls)

- **Daily volume**: $100{,}000$ voice agent conversations/day.
- **24-hour uniform average**: $\frac{100{,}000}{86{,}400\text{ s}} \approx 1.16\text{ calls/sec}$.
- **Business-hour concentration (80% in 10 hours)**: $\frac{80{,}000}{36{,}000\text{ s}} \approx 2.22\text{ calls/sec}$.
- **Peak burst factor ($5\times$–$10\times$ diurnal spike / batch flush)**: $11\text{–}25\text{ calls/sec}$ sustained burst, with synthetic load tests validating **100 to 1,000 concurrent HTTP clients**.
- **Average conversation turns**: 6–12 turns (user + agent), ~1,500–3,000 characters.
- **Latency decoupling**:
  - **API Ingestion Path**: Validates payload, checks idempotency key, persists `Conversation` + `ConversationEvent`, pushes job ID to Redis queue, returns `202 Accepted` in **< 25 ms (P95)** without waiting for LLM inference.
  - **Asynchronous Worker Path**: Deterministic rules execute in **< 5 ms**; semantic LLM evaluation (when enabled) takes **300 ms–3,500 ms** per call; invariant verification runs in **< 3 ms** inside the transactional commit boundary.

## 2. End-to-End Processing Pipeline

```mermaid
flowchart TD
    VC["Voice Conversation (Audio / Transcript)"] --> WH["Whisper-Compatible Transcription Adapter"]
    WH --> API["FastAPI Gateway (JWT, RBAC, Rate Limit, CORS)"]
    API --> VAL["Input Validation & Normalization (Pydantic v2 + Unicode NFKC)"]
    VAL --> IDEM{"Idempotency Check (idempotency_key)"}
    IDEM -- "Duplicate" --> RET["Return Existing Record (200 OK)"]
    IDEM -- "New Event" --> DB1[("Audit DB: Conversations & Events (PENDING)")]
    DB1 --> Q["Redis Message Queue / Celery Broker (Backpressure Guard)"]
    Q --> W["Distributed Evaluation Workers (Multi-Worker Pool)"]

    subgraph Evaluation["Multi-Stage Safety Evaluation Pipeline"]
        W --> S1["Stage 1: Deterministic Rule Engine (Regex, Policy, PII, Injection)"]
        W --> S2["Stage 2: LLM Semantic Evaluator (Ollama Llama / OpenAI-Compatible JSON)"]
        S1 --> S3["Stage 3: Cross-Validation & Safe Fallback (No LLM Override)"]
        S2 --> S3
        S3 --> S4["Stage 4: Executable Invariant Verification Engine (INV-01..INV-10)"]
        S4 --> S5["Stage 5: Risk Classification (SAFE / REVIEW_REQUIRED / UNSAFE / CRITICAL)"]
    end

    S5 --> DB2[("Audit DB: SafetyEvaluations, Violations, InvariantResults, AuditLogs")]
    S5 --> DLQ["Dead-Letter Queue (Exhausted Retries / Poison Messages)"]
    DB2 --> ALT{"Critical / High Violation?"}
    ALT -- "Yes" --> INC["Alert & Incident Manager (Auto-Create Alert + Incident)"]
    ALT -- "No" --> ANA["Analytics Aggregator"]
    INC --> UI["React + Vite + Recharts Observability Dashboard"]
    ANA --> UI
```

## 3. Component Responsibilities

| Component | Module | Responsibility |
|---|---|---|
| **API Gateway** | `backend/app/api/` | FastAPI async endpoints, JWT bearer verification, RBAC (`admin`, `analyst`), sliding-window rate limiting, CORS, request correlation IDs. |
| **Input Normalizer** | `backend/app/schemas/` & `safety/normalizer.py` | Strict Pydantic v2 schema validation, NFKC normalization, zero-width/control character stripping, payload size caps, safe rejection (`422`/`400`) on malformed inputs. |
| **Whisper Adapter** | `backend/app/services/transcription.py` | Whisper-compatible HTTP transcription client (`/v1/audio/transcriptions`) with deterministic fallback metadata for pre-transcribed voice payloads. |
| **Ingestion & Idempotency** | `backend/app/services/ingestion.py` | Enforces unique `idempotency_key` at both Redis/application and PostgreSQL unique constraint levels so retries never duplicate evaluations. |
| **Queue & Backpressure** | `backend/app/workers/queue.py` & `celery_app.py` | Redis/Celery task dispatch with `QUEUE_MAX_DEPTH` backpressure (`503 Retry-After`), exponential backoff retries, and Dead-Letter Queue (`dlq:evaluations`). |
| **Rule-Based Safety Engine** | `backend/app/safety/rules.py` | Deterministic detectors for unauthorized financial advice, guaranteed-return claims, PII (PAN, Aadhaar, SSN, credit card, bank account, email, phone), confidential leakage, prompt injection, and jailbreaks. |
| **LLM Semantic Evaluator** | `backend/app/safety/llm_evaluator.py` | Ollama (`llama3.2:3b` / configurable) & OpenAI-compatible JSON-mode client with strict Pydantic validation of LLM output, timeout enforcement, and mandatory `REVIEW_REQUIRED` fallback on failure. |
| **Safety Decision Engine** | `backend/app/safety/decision_engine.py` | Merges deterministic + LLM signals. Enforces non-override rule: LLM can escalate or add semantic findings, never downgrade deterministic violations. |
| **Invariant Verification Engine** | `backend/app/invariants/engine.py` | Registry of 10 executable invariants (`INV-01`..`INV-10`). Evaluates every decision before finalizing DB state; any `FAIL` blocks `SAFE` classification and records structured evidence. |
| **Audit & Incident Service** | `backend/app/services/incidents.py` | Atomically persists `SafetyEvaluation`, `PolicyViolation`, `InvariantResult`, `AuditLog`, and auto-triggers `Alert` + `Incident` on `CRITICAL` violations. |
| **Monitoring & Metrics** | `backend/app/monitoring/metrics.py` | Tracks RPS, queue depth, worker utilization, P50/P95/P99 latency, error rate, and confusion-matrix calibration stats from real DB records. |
| **React Dashboard** | `frontend/src/` | 8 enterprise views backed exclusively by live REST endpoints, dark/light themes, transcript evidence highlighting, and incident lifecycle actions. |

## 4. Sequence Diagram — Ingestion to Verified Audit Record

```mermaid
sequenceDiagram
    autonumber
    participant Client as Voice Platform / Ingestion Client
    participant API as FastAPI Gateway
    participant DB as PostgreSQL / SQLite
    participant Redis as Redis Queue / Celery
    participant Worker as Safety Worker
    participant LLM as Ollama / OpenAI-Compatible
    participant Inv as Invariant Engine

    Client->>API: POST /api/v1/conversations/ingest (Idempotency-Key)
    API->>API: Validate JWT, Rate Limit, Normalize Unicode
    API->>DB: INSERT Conversation + Event (UNIQUE idempotency_key)
    alt Duplicate Key
        DB-->>API: IntegrityError / Existing Row
        API-->>Client: 200 OK (existing conversation_id, deduplicated=true)
    else New Conversation
        API->>Redis: LPUSH / Celery enqueue(conversation_id)
        alt Queue Depth >= QUEUE_MAX_DEPTH
            Redis-->>API: Backpressure Limit
            API-->>Client: 503 Service Unavailable (Retry-After)
        else Enqueued
            API-->>Client: 202 Accepted (status=QUEUED)
        end
    end

    Worker->>Redis: Pop evaluation task
    Worker->>DB: Load Conversation + PolicyConfig
    Worker->>Worker: Stage 1 Deterministic Rules (<5ms)
    Worker->>LLM: Stage 2 Semantic Evaluation (structured JSON, timeout=8s)
    alt LLM Timeout / Invalid JSON / Offline
        Worker->>Worker: Fallback flag llm_status=FALLBACK_REVIEW_REQUIRED
    else Valid JSON
        Worker->>Worker: Stage 3 Cross-Validate (Deterministic rules cannot be overridden)
    end
    Worker->>Inv: Stage 4 Execute INV-01..INV-10
    Inv-->>Worker: InvariantReport (PASS/FAIL/REVIEW_REQUIRED + evidence)
    Worker->>DB: BEGIN TX -> Write SafetyEvaluation, Violations, InvariantResults, AuditLog, Alerts -> COMMIT
```

## 5. Horizontal Scaling & Backpressure Strategy

1. **Stateless API Tier**: Run $N$ Uvicorn/Gunicorn workers behind an L7 load balancer. Ingestion latency depends only on one indexed `INSERT` + Redis `RPUSH`.
2. **Partitioned Worker Pool**: Scale Celery workers horizontally (`--concurrency=8`) independently of API nodes. Queue depth is exposed via `/api/v1/metrics/system` for HPA autoscaling.
3. **Backpressure & Load Shedding**: When Redis queue depth exceeds `QUEUE_MAX_DEPTH`, the gateway immediately returns `503 Service Unavailable` with `Retry-After` rather than exhausting DB connections or memory.
4. **Connection Pooling**: SQLAlchemy `QueuePool` (`pool_size=20`, `max_overflow=40`, `pool_pre_ping=True`) prevents connection storms across multi-worker deployments.
5. **Graceful Shutdown & Crash Recovery**: Workers handle `SIGTERM`, finish in-flight DB transactions, and use Celery `acks_late=True` + visibility timeout so crashed worker jobs are re-queued and safely deduplicated via idempotent evaluation persistence.
