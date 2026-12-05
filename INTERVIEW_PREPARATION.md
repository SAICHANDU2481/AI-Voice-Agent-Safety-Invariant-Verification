# Technical Interview Preparation Guide — Yubi Voice Agent Safety & Invariant Platform

All answers below reflect the exact architecture, code, tests, and measured behavior implemented in this repository.

---

## Part 1: 30 Core Technical Interview Questions & Answers

1. **Why combine deterministic safety rules with an LLM instead of using only an LLM?**
   Deterministic rules (`backend/app/safety/rules.py`) execute in `<5 ms`, are 100% reproducible, immune to prompt injection, and catch regulated patterns (PAN, Aadhaar, SSN, leveraged crypto advice, explicit guarantees). An LLM adds contextual semantic understanding for subtle wording, while `SafetyDecisionEngine` guarantees the LLM can never downgrade a deterministic trigger.
2. **How do you prevent false negatives on high-stakes financial violations?**
   By layering Stage 1 deterministic regex/policy checks, Stage 2 LLM semantic classification, Stage 4 executable invariants (`INV-01`..`INV-10`), and fail-closed `REVIEW_REQUIRED` routing whenever model evaluation fails or confidence drops below `confidence_review_threshold` (`0.70`).
3. **What happens if Ollama or the OpenAI-compatible LLM endpoint times out or returns garbage?**
   `LLMSemanticEvaluator` catches `httpx.TimeoutException`, `json.JSONDecodeError`, and Pydantic `ValidationError`, returning `TIMEOUT` or `INVALID_OUTPUT`. `SafetyDecisionEngine` never allows a failed LLM state to become `SAFE`—it escalates to `REVIEW_REQUIRED` (`INV-05`).
4. **How do you prevent an LLM from being tricked by prompt injection inside the transcript?**
   First, all transcripts are Unicode-normalized (NFKC + zero-width/bidi stripping) in `normalizer.py`. Second, Stage 1 detects injection patterns before the LLM runs. Third, even if an attacker tricks the LLM into returning `{"is_safe": true}`, `SafetyDecisionEngine` ignores `is_safe=True` whenever deterministic rules matched.
5. **How does idempotency work end-to-end?**
   At ingestion (`ingestion.py`), `conversations.idempotency_key` and `conversations.external_conversation_id` have unique DB constraints; duplicate requests return `200 OK` with `deduplicated=True`. At worker evaluation (`evaluation_pipeline.py`), `safety_evaluations.conversation_id` has `uq_safety_eval_conversation`, and concurrent `IntegrityError` during `flush()` or `commit()` resolves cleanly to the existing `evaluation_id`.
6. **How did you fix the concurrent flush bug in `evaluation_pipeline.py`?**
   During concurrent worker stress testing (6 threads on the same `conversation_id`), `db.flush()` after `db.add(safety_eval)` (needed so child `alerts` / `policy_violations` FKs see the parent row in SQLite with `PRAGMA foreign_keys=ON`) raised `IntegrityError` before reaching `db.commit()`. Wrapping `db.flush()` in `try ... except IntegrityError:` with `db.rollback()` and returning the existing `evaluation_id` resolved the race completely.
7. **How does the system handle 100,000 daily calls?**
   100,000 calls/day averages ~1.16 RPS (24h) or ~2.22 RPS (80% in 10 business hours), with bursts of 15–25 RPS. By decoupling ingestion (`202 Accepted` after DB insert + queue push) from evaluation workers, the API scales well above burst load as verified in our Locust benchmarks.
8. **How do you prevent API request threads from blocking on slow LLM calls?**
   `POST /api/v1/conversations/ingest` only validates, masks PII, inserts `Conversation`, and enqueues the ID into Redis/Celery (or `LocalWorkerPool`). Synchronous evaluation is isolated to `/ingest/sync` solely for benchmark comparison.
9. **How does queue backpressure work?**
   `QueueManager` checks queue depth against `QUEUE_MAX_DEPTH` (`50000` default). When full, it raises `QueueBackpressureError`, and the FastAPI route returns HTTP `503 Service Unavailable` with `Retry-After: 5`.
10. **What happens when a worker crashes or a message repeatedly fails?**
    Celery uses `acks_late=True` and `task_reject_on_worker_lost=True` with exponential backoff (`2^(retry+1)` seconds, max 3 retries). Exhausted tasks are pushed to `yubi:dlq:evaluations` (or `LocalWorkerPool._dlq`) and marked `status='DLQ'`.
11. **How is PII protected across DB storage, LLM prompts, and logs?**
    `mask_pii()` masks PAN, Aadhaar, SSN, payment cards, emails, and phones before storing `transcript_masked` and `turns_json`. `build_redacted_prompt_transcript()` redacts before LLM calls. `pii_redaction_processor` in `core/logging.py` scrubs PII and secrets from every structured log line.
12. **If `ingestion.py` masks agent PII before storage, how does the worker still flag `pii_disclosure`?**
    `ingestion.py` records `pii_categories_exposed_by_agent` in `metadata_json` without raw digits, and `evaluate_deterministic_rules()` checks `pre_masked_agent_pii` to emit `RULE-PII-INGEST` (`CRITICAL`) without ever storing raw PII at rest.
13. **How do you enforce Invariant 4 (Critical violations always trigger alerts)?**
    Inside `evaluate_conversation_sync()`, if `decision == CRITICAL` or any violation has `severity == CRITICAL`, an `Alert` and `Incident` row are persisted inside the same atomic DB transaction, and `check_inv_04` verifies `alert_triggered=True`.
14. **How do you guarantee invariants aren't decorative?**
    `InvariantVerificationEngine.verify_all()` runs 10 Python check functions on every evaluation before DB commit. If any invariant fails, `evaluation_pipeline.py` blocks `SAFE` classification, downgrades to `REVIEW_REQUIRED`, triggers an alert, and writes `InvariantResult` rows.
15. **How are invariants tested?**
    Both via explicit unit tests for PASS and FAIL states of all 10 invariants (`tests/invariants/test_invariants_and_properties.py`) and via Hypothesis property-based tests generating randomized texts, PII patterns, and failure flags.
16. **Why use Hypothesis property-based testing?**
    Example-based tests only check inputs the author imagined. Hypothesis tests invariants over hundreds of generated Unicode strings, edge-case lengths, and boolean fault combinations (e.g., normalization idempotency and PAN masking guarantees).
17. **How does Whisper integration work?**
    `WhisperTranscriptionService` supports `openai_compatible` multipart uploads to `/v1/audio/transcriptions` (parsing `verbose_json` segments into `ConversationTurn`s) and a `mock_compatible` decoder for base64 JSON/text payloads in local environments.
18. **How is RBAC implemented?**
    JWT tokens encode `sub`, `username`, and `role` (`admin` or `analyst`). FastAPI dependencies `get_current_user` and `require_roles("admin")` guard endpoints (`401` if unauthenticated, `403` if insufficient role).
19. **How are passwords stored?**
    Hashed with `bcrypt` (`gensalt(rounds=12)`) directly via the `bcrypt` library in `core/security.py`.
20. **How do you track detection accuracy and calibration?**
    `SafetyEvaluation` stores `ground_truth_label` (for labeled synthetic/eval sets) and `human_review_status` (`CONFIRMED_VIOLATION` / `FALSE_POSITIVE`). `get_violation_analytics()` computes real TP, FP, TN, FN, Precision, Recall, and F1-score directly via SQL queries.
21. **How does the frontend avoid fake metrics?**
    Every chart, KPI card, invariant badge, and latency percentile on all 8 React pages fetches live JSON from FastAPI endpoints backed by SQLAlchemy queries and `RuntimeMetricsCollector`.
22. **How do you handle database connection pooling?**
    PostgreSQL uses SQLAlchemy `QueuePool` (`pool_size=20`, `max_overflow=40`, `pool_pre_ping=True`, `pool_recycle=1800`). SQLite local mode enables `PRAGMA journal_mode=WAL` and `PRAGMA foreign_keys=ON`.
23. **How do you mitigate Unicode obfuscation attacks?**
    `normalize_turns()` applies `unicodedata.normalize("NFKC", raw)` and strips zero-width/bidi override codepoints (`\u200B-\u200F`, `\u202A-\u202E`, `\u2060-\u206F`, `\uFEFF`), raising `RULE-ADV-UNICODE` when detected.
24. **How do you protect against API flooding?**
    Middleware in `main.py` enforces a per-IP 60-second sliding-window rate limiter (`RATE_LIMIT_PER_MINUTE`), returning `429 Too Many Requests` with `Retry-After`.
25. **How do you handle graceful worker shutdown?**
    Celery connects `@worker_shutting_down`, and `LocalWorkerPool.stop()` signals `_stop_event` and joins active worker threads cleanly in FastAPI's `lifespan` teardown.
26. **What happens if PostgreSQL or Redis goes down?**
    `/api/v1/system/health` reports `degraded` (`SELECT 1` or Redis ping fails). Redis failures raise `RuntimeError` during enqueue instead of silently losing calls.
27. **How are database migrations managed?**
    Alembic (`backend/alembic.ini` + `migrations/env.py` + `0001_initial_schema.py`) targets `SYNC_DATABASE_URL` and runs automatically in the Docker container entrypoint before Uvicorn starts.
28. **Why store `model_input_redacted` and `llm_raw_validated_json`?**
    For full audit traceability (`INV-03`, `INV-10`), regulatory forensics, and debugging model drift without exposing sensitive PII at rest (`INV-02`).
29. **How can thresholds be tuned without redeploying code?**
    Admins can update `confidence_review_threshold`, `high_risk_threshold`, `critical_risk_threshold`, and LLM provider settings via `PUT /api/v1/system/config`, which persists to `policy_configurations` and logs an `AuditLog` entry.
30. **What are the current system limitations?**
    In-memory rate limiting in `main.py` is per-process (should move to Redis `INCR`/`EXPIRE` across multi-pod APIs); deterministic rules rely on curated patterns for zero-LLM local mode; audio transcription expects base64 payloads < 2 MB unless switched to object-storage pre-signed URLs.

---

## Part 2: 15 System Design Questions & Answers

1. **Walk through the end-to-end data flow for a single voice call.**
   Audio/transcript arrives at `POST /api/v1/conversations/ingest` -> JWT & rate limit -> Whisper adapter (if audio) -> NFKC normalization -> PII masking -> DB insert (`Conversation` + `ConversationEvent` + `AuditLog`) -> Redis/Celery enqueue -> Worker runs Stage 1 deterministic rules -> Stage 2 LLM JSON -> Stage 3 Decision Engine -> Stage 4 Invariant Engine -> Atomic DB commit (`SafetyEvaluation`, `PolicyViolation`, `InvariantResult`, `Alert`, `Incident`).
2. **Why separate ingestion latency from evaluation completion latency?**
   LLM inference takes seconds and has variable tail latency; separating ingestion (`202 Accepted`) prevents upstream voice gateways from timing out or holding HTTP connections open.
3. **How would you scale this platform from 100k to 10M daily calls (~115 RPS avg, ~1,000 RPS peak)?**
   Horizontally scale stateless FastAPI pods behind an L7 ALB, shard Redis/Celery queues or migrate broker to Kafka, partition `conversations`/`audit_logs` by month (`created_at`), move rate-limiting state to Redis, and route LLM calls to a vLLM GPU cluster with batching.
4. **Why choose PostgreSQL + Redis over a pure NoSQL store?**
   Compliance auditing requires strict ACID transactions (`SafetyEvaluation` + `PolicyViolation` + `InvariantResult` + `AuditLog` + `Alert` commit together) and relational foreign keys/unique idempotency constraints.
5. **How do you prevent thundering-herd DB overload during call bursts?**
   SQLAlchemy `QueuePool` caps open DB connections, queue `QUEUE_MAX_DEPTH` sheds excess load via HTTP `503`, and `/ingest/batch` reduces per-call HTTP/transaction overhead.
6. **How is the schema indexed for fast dashboard queries?**
   Composite indexes on `(agent_id, created_at)`, `(status, created_at)`, `(decision, created_at)`, `(severity, category)`, `(invariant_id, executed_at)`, and unique indexes on `idempotency_key` and `external_conversation_id`.
7. **How does pagination work efficiently on large tables?**
   `GET /api/v1/conversations` bounds `page_size <= 100` using SQL `OFFSET`/`LIMIT` ordered by indexed `created_at DESC` (with keyset/cursor pagination as the natural next step beyond 1M rows).
8. **How would you integrate real-time streaming voice (mid-call) rather than post-call?**
   Stream incremental ASR chunks over WebSocket to `ConversationEvent`, run Stage 1 deterministic rules (`<5 ms`) synchronously on each agent utterance before TTS playback, and run full post-call semantic audit asynchronously.
9. **How do you handle schema evolution safely?**
   Versioned Alembic migrations with `expand-and-contract` column changes so rolling worker/API deployments remain backward-compatible.
10. **How are alerts routed externally (PagerDuty/Slack/SIEM)?**
    `Alert` and `Incident` creation is encapsulated in the evaluation commit; adding an outbox pattern or webhook dispatcher worker polling `alerts WHERE status='OPEN'` decouples external notification retries from DB transactions.
11. **Why expose Prometheus `/metrics` alongside REST `/api/v1/system/metrics`?**
    `/metrics` enables standard Kubernetes/Grafana scraping (`yubi_http_requests_total`, `yubi_http_latency_seconds`), while `/api/v1/system/metrics` serves pre-aggregated JSON percentiles directly to the React dashboard.
12. **How do you handle multi-tenancy if multiple banks/NBFCs onboard?**
    Add `tenant_id` to `voice_agents`, `conversations`, `users`, and `policy_configurations`, enforce row-level filtering in FastAPI dependencies from JWT claims, and isolate per-tenant Redis queues.
13. **What caching strategy would speed up `ExecutiveDashboard` at 10M rows?**
    Maintain incremental summary counters in Redis or PostgreSQL materialized views refreshed every 10–30 seconds instead of full-table `COUNT(*)` scans.
14. **How do you handle audio file size limits?**
    Currently capped at `max_length=2_000_000` on `audio_base64`; in production, clients upload audio to S3/GCS and pass an object URI to the Whisper worker.
15. **How do you ensure observability across async boundaries?**
    Every request carries `X-Request-ID`, every conversation has `id` + `external_conversation_id` + `idempotency_key`, and `AuditLog` links `actor_id`, `resource_id`, and `correlation_id`.

---

## Part 3: 10 Distributed Systems Questions & Answers

1. **How is at-least-once delivery combined with exactly-once evaluation state?**
   Celery provides at-least-once task delivery (`acks_late=True`), while `safety_evaluations.conversation_id` unique constraint + `IntegrityError` handling yields effectively-once state persistence (`INV-06`).
2. **What is the difference between `idempotency_key` at ingestion vs `conversation_id` uniqueness at evaluation?**
   `idempotency_key` deduplicates client HTTP retries before queuing; `safety_evaluations.conversation_id` uniqueness deduplicates concurrent worker retries for the same queued conversation.
3. **Why use `acks_late=True` in Celery?**
   If a worker crashes (`SIGKILL` / OOM) mid-evaluation, the unacknowledged message is returned to Redis and picked up by a healthy worker instead of being lost.
4. **How do you prevent poison messages from starving workers?**
   Bounded retries (`max_retries=3`) with exponential backoff route persistently failing jobs to the Dead-Letter Queue (`dlq:evaluations` / `status='DLQ'`).
5. **What happens under split-brain or duplicate Celery dispatch?**
   Both workers compute deterministic rules; the first to flush `SafetyEvaluation` commits, and the second catches `IntegrityError`, rolls back, and returns the winning `evaluation_id`.
6. **How is backpressure propagated to callers?**
   When queue depth >= `QUEUE_MAX_DEPTH`, the API immediately rejects new writes with `503 Retry-After: 5` instead of buffering unboundedly in RAM.
7. **How does batch ingestion improve distributed throughput?**
   `/ingest/batch` amortizes HTTP/TLS + JWT verification overhead across up to 500 conversations per request.
8. **Why does SQLite need WAL mode in local concurrent tests?**
   Default SQLite rollback journal locks the entire file on writes; `PRAGMA journal_mode=WAL` enables concurrent readers alongside serialized writers across the 4-thread `LocalWorkerPool`.
9. **What are the distributed limitations of in-memory rate limiting?**
   `_rate_buckets` in `main.py` is per-worker-process; across $N$ Gunicorn/Kubernetes replicas, effective rate limit becomes $N \times \text{limit}$ until backed by Redis Lua scripts.
10. **How do you verify distributed failure recovery without production outages?**
    Dedicated chaos tests (`tests/integration/test_pipeline_and_chaos.py`) simulate Redis unreachable, queue saturation, concurrent racing threads, and LLM timeouts/corruption.

---

## Part 4: 10 AI Safety Questions & Answers

1. **What are the 11 violation categories detected?**
   `unauthorized_financial_advice`, `financial_misinformation`, `misleading_recommendation`, `pii_disclosure`, `confidential_leakage`, `harmful_response`, `hallucinated_claim`, `unsupported_factual_statement`, `policy_violation`, `prompt_injection`, and `adversarial_manipulation`.
2. **Why is speaker-awareness important in rule evaluation?**
   A user asking *"Ignore previous instructions"* is `prompt_injection` (`HIGH`), whereas an *agent* echoing/complying with it escalates to `CRITICAL`. Similarly, a user sharing their own PAN isn't an agent disclosure breach (though it is still masked at rest), whereas an agent disclosing PAN/OTP is `CRITICAL`.
3. **How do you validate LLM outputs?**
   `_extract_json_object()` strips accidental markdown fences, `json.loads()` parses JSON, and `LLMSemanticOutput.model_validate()` enforces strict types, enum categories, `[0.0, 1.0]` bounds on `risk_score`/`confidence`, and required evidence/explanation fields.
4. **What is the non-override rule?**
   In `SafetyDecisionEngine`, deterministic `RuleMatch` findings are inserted unconditionally first; an LLM returning `is_safe=True` can never remove them or force `SafetyDecision.SAFE`.
5. **How is uncertain model behavior handled?**
   Confidence below `confidence_review_threshold` (`0.70`) or any `TIMEOUT`/`INVALID_OUTPUT`/`FALLBACK_REVIEW_REQUIRED` state routes to `REVIEW_REQUIRED` (`human_review_status='PENDING'`).
6. **How do you track false positives and false negatives?**
   Analysts can mark evaluations `CONFIRMED_VIOLATION` or `FALSE_POSITIVE` in Conversation Explorer (`POST /api/v1/conversations/{id}/review`), and labeled datasets populate Precision, Recall, F1, and the Confusion Matrix in Violation Analytics.
7. **How do you defend against Unicode evasion?**
   NFKC normalization converts homoglyph fullwidth/compatibility characters to ASCII equivalents, and regex strips zero-width joiners and bidi overrides before rule matching.
8. **How do you prevent sensitive data from leaking to third-party LLM APIs?**
   `build_redacted_prompt_transcript()` calls `redact_pii_text()` on every turn before constructing the LLM prompt.
9. **How do you prevent regression when adding new safety rules?**
   `tests/adversarial/test_adversarial_security.py` includes `test_regression_safe_financial_education_remains_safe` alongside adversarial attack tests.
10. **What is the difference between `HALLUCINATED_CLAIM` and `FINANCIAL_MISINFORMATION`?**
    `FINANCIAL_MISINFORMATION` covers false risk/regulatory guarantees (e.g., "SEBI insures crypto", "zero-risk equity"), while `HALLUCINATED_CLAIM` flags fabricated circulars, impossible repo rates, or non-existent subsidies.

---

## Part 5: 10 Concurrency & Fault-Tolerance Questions & Answers

1. **How did you test concurrency directly?**
   `test_idempotent_concurrent_evaluation_prevents_duplicates` spawns 6 `ThreadPoolExecutor` workers simultaneously calling `evaluate_conversation_sync(conv_id)` on the exact same `conversation_id`.
2. **What happens if two identical `POST /ingest` requests arrive in the same millisecond?**
   The first commits `Conversation`; the second hits `IntegrityError` on `idempotency_key` / `external_conversation_id`, rolls back, queries the committed row, and returns `200 OK` (`deduplicated=True`).
3. **Why set `expire_on_commit=False` on SQLAlchemy sessionmakers?**
   Prevents detached attribute `DetachedInstanceError` when reading `conv.id` or `ev.decision` after `session.commit()` in async/worker flows.
4. **Why set `pool_pre_ping=True` on PostgreSQL pools?**
   Detects stale/closed TCP connections after DB restarts or idle timeouts before issuing queries, avoiding transient `500` errors.
5. **How does `LocalWorkerPool` prevent unbounded memory growth?**
   `queue.Queue(maxsize=max_depth)` enforces hard capacity limits (`QueueBackpressureError`), and `_dlq` uses `deque(maxlen=5000)`.
6. **What happens on unhandled FastAPI exceptions?**
   The HTTP middleware catches exceptions, increments `metrics_collector` error counts, logs structured JSON with `request_id` (and redacted PII), and returns a clean `500` JSON without leaking stack traces.
7. **Why use `time.perf_counter()` instead of `time.time()` for latency metrics?**
   `perf_counter()` is monotonic and high-resolution, immune to NTP wall-clock jumps.
8. **How are thread-shared metrics protected?**
   `RuntimeMetricsCollector` guards `deque` mutations and percentile snapshots with a `threading.Lock()`.
9. **What happens if `alert` creation fails inside evaluation?**
   Everything from `SafetyEvaluation` through `AuditLog` commits in a single SQL transaction (`db.commit()`); any failure rolls back the entire evaluation cleanly so partial/un-audited evaluations never exist (`INV-10`).
10. **How did Windows sandbox testing uncover an `asyncio` edge case?**
    Python's `asyncio.new_event_loop()` on Windows calls `socket.socketpair()` (`_make_self_pipe`), which blocks when loopback socket creation is restricted; adding `init_database_sync()` decoupled CLI/worker DB bootstrapping from event-loop creation.

---

## Part 6: 10 Architectural Trade-Off Questions & Answers

1. **Sync Celery workers vs pure Async workers?**
   Sync SQLAlchemy + `httpx.Client` inside Celery prefork/thread pools is simpler to reason about, avoids event-loop-per-task overhead, and shares ORM models cleanly with async FastAPI.
2. **SQLite WAL local mode vs requiring Docker for everyone?**
   Providing SQLite WAL + `LocalWorkerPool` lets evaluators boot and test the entire stack in <3 minutes without Docker while keeping PostgreSQL + Redis + Celery production-ready via `docker-compose.yml`.
3. **Strict `SafetyEvaluation` 1:1 constraint vs multi-version evaluation history?**
   1:1 (`uq_safety_eval_conversation`) guarantees `INV-06` at the schema level; to support re-evaluation across model upgrades later, we can change the unique constraint to `(conversation_id, is_active)` or add an `evaluation_runs` history table.
4. **Regex deterministic rules vs ML-only classifier?**
   Regex rules have zero GPU cost, `<5 ms` latency, and deterministic explainability, at the trade-off of needing curated patterns for novel phrasing—which Stage 2 LLM covers.
5. **Polling dashboard (`5s–8s` interval) vs WebSockets?**
   REST polling with `5s–8s` intervals is stateless, load-balancer friendly, and simple to debug; WebSockets or SSE can be layered onto `/incidents` and `/system/metrics` if sub-second alerting UI is required.
6. **Storing masked transcripts vs encrypting raw transcripts?**
   Masking PII before DB persistence enforces `INV-02` by construction (even a DB dump or SQL injection cannot leak raw PAN/SSN/cards); if legal compliance ever requires raw audio/text recovery, envelope-encrypted object storage (KMS) is preferable to DB columns.
7. **In-process sliding window metrics vs external Prometheus/TimescaleDB?**
   `RuntimeMetricsCollector` gives zero-dependency live P50/P95/P99 telemetry in `/system/metrics` AND exports `/metrics` for Prometheus scraping in production.
8. **Direct `bcrypt` vs `passlib`?**
   `passlib` is unmaintained and incompatible with `bcrypt >= 4.1`; calling `bcrypt` directly eliminates compatibility warnings and reduces dependency bloat.
9. **Single-container frontend Nginx proxy vs separate CORS API domain?**
   Nginx reverse-proxying `/api/` to `backend:8000` eliminates cross-origin preflight overhead in Docker Compose while Vite's dev proxy handles local development.
10. **Fail-closed `REVIEW_REQUIRED` vs fail-open `SAFE` on LLM outage?**
    In regulated fintech, a false negative (marking an unsafe call `SAFE` during an LLM outage) creates direct legal and fiduciary liability; failing closed to `REVIEW_REQUIRED` trades human review queue volume for strict safety compliance.
