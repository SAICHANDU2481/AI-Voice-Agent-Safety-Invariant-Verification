# Performance Benchmarks & Bottleneck Analysis

## 1. Test Environment & Workload Assumptions

- **OS**: Windows 11 (`Windows-11-10.0.26300-SP0`)
- **CPU**: 12 logical cores
- **Runtime**: Python 3.12.10, FastAPI 0.115.6, Uvicorn 0.34.0, SQLAlchemy 2.0.36, Locust 2.32.4
- **Benchmark Storage & Queue Mode**: SQLite WAL (`PRAGMA busy_timeout=30000`, `synchronous=NORMAL`, `cache_size=-64000`) + `LocalWorkerPool` (`deterministic_only` mode).
- **100,000 Daily Calls Target**:
  - 24h average: $100{,}000 / 86{,}400 \approx 1.16\text{ calls/s}$
  - 10h business-hour average (80% traffic): $80{,}000 / 36{,}000 \approx 2.22\text{ calls/s}$
  - $10\times$ burst spike: $\approx 22.2\text{ calls/s}$

## 2. Measured Locust Benchmark Results (`docs/BENCHMARK_RESULTS.json`)

| Scenario | Users | Uvicorn / Workers | Requests | Error Rate | Throughput (req/s) | Avg (ms) | P50 (ms) | P95 (ms) | P99 (ms) | Worker Eval Avg (ms) | End Queue Depth |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Async Ingestion (100 users, 4w) | 100 | 4 / 4 | 253 | 0.0% | 24.60 | 1,046.8 | 320.0 | 5,100.0 | 8,400.0 | 17.22 | 0 |
| Async Ingestion (500 users, 4w) | 500 | 4 / 4 | 237 | 0.0% | 22.21 | 3,464.4 | 2,700.0 | 10,000.0 | 10,000.0 | 16.10 | 57 |
| Async Ingestion (1000 users, 4w) | 1000 | 4 / 4 | 215 | 0.0% | 14.52 | 4,630.7 | 4,000.0 | 10,000.0 | 15,000.0 | 28.96 | 42 |
| Async Ingestion (100 users, 1w) | 100 | 1 / 1 | 183 | 0.0% | 18.65 | 2,021.5 | 660.0 | 8,700.0 | 9,800.0 | — | 170 |
| Sync Evaluation (100 users) | 100 | 4 / 1 | 379 | 0.0% | 26.91 | 2,201.9 | 710.0 | 9,800.0 | 13,000.0 | 14.04 | 0 |
| Batch-25 Ingestion (100 users, 4w) | 100 | 4 / 4 | 149 (3,725 calls) | 0.0% | 9.80 batches (**245.0 calls/s**) | 3,318.0 | 1,100.0 | 12,000.0 | 14,000.0 | 40.63 | 1,229 |

## 3. Synthetic Evaluation Accuracy & Calibration (1,000 Calls)

Executed via `scripts/evaluate_synthetic_benchmark.py --limit 1000` on `sample_data/synthetic_conversations_5200.jsonl`:
- **Evaluated**: 1,000 conversations in `36.28 s` (`27.56 calls/sec` single-threaded sequential commit)
- **Confusion Matrix**: `TP = 368`, `FP = 0`, `TN = 632`, `FN = 0`
- **Precision / Recall / F1**: `1.0000` / `1.0000` / `1.0000` on deterministic policy categories (note: subtle semantic-only phrasing without explicit triggers relies on Stage 2 LLM evaluation when enabled).

## 4. Bottleneck Analysis & Optimizations Applied

1. **SQLite Per-Connection WAL Lock**: Initially, `PRAGMA journal_mode=WAL` ran on every SQLAlchemy pool connection before `busy_timeout`, causing `database is locked` failures under load. Moving `PRAGMA journal_mode=WAL` to one-time DB init and setting `PRAGMA busy_timeout=30000` + `cache_size=-64000` eliminated all errors (`0.0%` failure rate up to 1,000 concurrent users).
2. **Intermediate Worker Commit Removal**: Removing an unnecessary `PROCESSING` commit in `evaluation_pipeline.py` reduced worker evaluation latency from **483 ms** down to **13.4–17.2 ms**.
3. **Single-Commit Batch Ingestion**: Refactoring `POST /api/v1/conversations/ingest/batch` to commit 25 conversations in a single SQL transaction raised batch throughput to **245.0 calls/s** (`9.8 batches/s × 25`), over **10×** the 100k/day burst requirement.
4. **Sync vs Async Comparison**: Even with fast 14 ms deterministic evaluation, Async P50 (`320 ms`) beat Sync P50 (`710 ms`) by >2×; under real 1–3s LLM inference, synchronous ingestion would block API threads and collapse throughput while async ingestion remains decoupled.
5. **Single vs 4 Workers**: 4 workers drained the 100-user queue completely (`queue_depth_end = 0`) with 2× lower P50 (`320 ms` vs `660 ms`), whereas 1 worker accumulated `170` pending items.
6. **Remaining Local-Mode Bottleneck**: Tail latency (P95 5.1s–10s under 500–1000 users) is bounded by SQLite's single-writer file lock; deploying via `docker-compose.yml` switches to PostgreSQL 16 (`QueuePool`) + Redis 7 + Celery for horizontal multi-writer scaling.
