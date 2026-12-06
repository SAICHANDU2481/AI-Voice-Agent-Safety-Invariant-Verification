# AI Voice Agent Safety & Invariant Verification Platform

Production-oriented AI safety observability, hybrid policy enforcement, and deterministic invariant verification platform built for auditing autonomous financial voice agents at **100,000+ daily calls**.

## Key Capabilities

- **Hybrid Multi-Stage Safety Engine**:
  - **Stage 1 (Deterministic Rules)**: Sub-5ms regex & structural detectors across 11 violation categories (unauthorized financial advice, financial misinformation, misleading recommendations, PII disclosure, confidential leakage, harmful responses, hallucinated claims, unsupported statements, policy bypass, prompt injection, and adversarial manipulation).
  - **Stage 2 (Semantic LLM Evaluator)**: Ollama (`llama3.2:3b`) & OpenAI-compatible structured JSON evaluation with strict Pydantic validation and PII-redacted prompts.
  - **Stage 3 (Non-Override Decision Engine)**: LLM outputs can never downgrade deterministic triggers; timeouts, invalid JSON, or low-confidence evaluations fail closed to `REVIEW_REQUIRED`.
- **Executable Invariant Verification Engine (`INV-01` .. `INV-10`)**: Independent registry evaluating every safety outcome prior to persistence, blocking `SAFE` classification if any invariant fails.
- **Distributed & Fault-Tolerant Architecture**: FastAPI async gateway, idempotency keys (`200 OK` deduplication), queue backpressure (`503 Retry-After`), Redis + Celery distributed workers (plus zero-dependency `LocalWorkerPool` mode), exponential retries, and Dead-Letter Queue (`dlq:evaluations`).
- **Enterprise React Observability Dashboard**: 8 live API-backed pages (Executive Dashboard, Conversation Explorer with evidence highlighting, Violation Analytics & Confusion Matrix, Invariant Monitoring, Agent Health, Incident Management, System Performance, Configuration) with dark/light themes.
- **Security & Privacy**: JWT authentication, `admin`/`analyst` RBAC, bcrypt password hashing, per-IP sliding-window rate limiting, Unicode NFKC + zero-width/bidi sanitization, and PII masking at ingestion and in structured logs.

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/ADR_AND_THREAT_MODEL.md](docs/ADR_AND_THREAT_MODEL.md) for Mermaid pipeline/sequence diagrams, 100k/day scaling math, ADRs, failure matrix, and threat model.

## One-Command Execution Routine (< 3 Minutes)

**Docker (Production Stack: PostgreSQL 16 + Redis 7 + Celery + FastAPI + React/Nginx):**
```bash
make run
# or: docker compose up --build
```

**Local Mode (Zero-Dependency Windows/Python/Node — No Docker Required):**
```powershell
make local
# or: powershell -ExecutionPolicy Bypass -File scripts/start_local.ps1
```
This initializes SQLite WAL, seeds RBAC (`admin` / `YubiAdmin!2026`, `analyst` / `YubiAnalyst!2026`), evaluates `120` sample calls end-to-end, and launches the API (`http://127.0.0.1:8000`) and React dashboard (`http://localhost:5173`).

## Quick Start (Step-by-Step Local Mode)

### 1. Backend Setup & Seeded Synthetic Data
```powershell
cd backend
.\.venv\Scripts\python.exe ..\scripts\bootstrap_db.py
.\.venv\Scripts\python.exe ..\scripts\generate_synthetic_data.py
.\.venv\Scripts\python.exe ..\scripts\evaluate_synthetic_benchmark.py --limit 500
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 2. Frontend Dashboard
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.
- **Admin**: `admin` / `YubiAdmin!2026`
- **Analyst**: `analyst` / `YubiAnalyst!2026`

Or run the one-step PowerShell script: `.\scripts\start_local.ps1`

## Production Docker Deployment (PostgreSQL + Redis + Celery + Nginx)

```bash
docker compose up --build
```
- Frontend Dashboard: `http://localhost:3000`
- Backend API & OpenAPI Docs: `http://localhost:8000/docs`
- Prometheus Metrics: `http://localhost:8000/metrics`

## Testing & Benchmarking

```powershell
# Run full automated test suite (Unit, Invariants, Hypothesis Property-Based, Adversarial, Chaos, HTTP Integration)
cd backend
.\.venv\Scripts\python.exe -m pytest ..\tests -v

# Run Locust performance benchmarks (100, 500, 1000 concurrent users + Sync vs Async + Batch)
.\.venv\Scripts\python.exe ..\scripts\run_benchmarks.py
```

Measured benchmark results are documented in [docs/BENCHMARKS.md](docs/BENCHMARKS.md) and [docs/BENCHMARK_RESULTS.json](docs/BENCHMARK_RESULTS.json).
Interview preparation guide (85 Q&As grounded in actual implementation) is in [INTERVIEW_PREPARATION.md](INTERVIEW_PREPARATION.md).
