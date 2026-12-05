"""FastAPI Application Entrypoint with Security, Rate Limiting, Metrics, and Lifespan Management."""

from collections import defaultdict, deque
from contextlib import asynccontextmanager
import time
import uuid
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from app.api import analytics, auth, conversations, incidents, invariants, system
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.database.init_db import init_database
from app.database.session import async_engine
from app.monitoring.metrics import metrics_collector
from app.workers.queue_manager import get_local_pool

settings = get_settings()
configure_logging(settings.LOG_LEVEL)
logger = get_logger(__name__)

HTTP_REQUESTS = Counter("yubi_http_requests_total", "Total HTTP requests", ["method", "path", "status"])
HTTP_LATENCY = Histogram("yubi_http_latency_seconds", "HTTP request latency", ["path"])

_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("platform_starting", env=settings.APP_ENV, queue_inmemory=settings.USE_INMEMORY_QUEUE)
    await init_database(seed_defaults=True)
    if settings.USE_INMEMORY_QUEUE:
        get_local_pool(settings).start()
    yield
    if settings.USE_INMEMORY_QUEUE:
        get_local_pool(settings).stop(timeout_sec=5.0)
    await async_engine.dispose()
    logger.info("platform_shutdown_complete")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
)


@app.middleware("http")
async def security_rate_limit_and_metrics_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()

    # Sliding window rate limiter (skips /health and /metrics)
    if request.url.path not in {"/api/v1/system/health", "/metrics"}:
        bucket = _rate_buckets[client_ip]
        cutoff = now - 60.0
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= settings.RATE_LIMIT_PER_MINUTE:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Retry shortly."},
                headers={"Retry-After": "10", "X-Request-ID": request_id},
            )
        bucket.append(now)

    t0 = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        metrics_collector.record_api_request(elapsed_ms, is_error=True)
        logger.error("unhandled_http_exception", path=request.url.path, request_id=request_id, error=str(exc))
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "request_id": request_id},
        )

    elapsed_sec = time.perf_counter() - t0
    elapsed_ms = elapsed_sec * 1000.0
    is_error = response.status_code >= 500
    metrics_collector.record_api_request(elapsed_ms, is_error=is_error)
    HTTP_REQUESTS.labels(request.method, request.url.path, str(response.status_code)).inc()
    HTTP_LATENCY.labels(request.url.path).observe(elapsed_sec)

    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/metrics")
async def prometheus_metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


app.include_router(auth.router)
app.include_router(conversations.router)
app.include_router(analytics.router)
app.include_router(invariants.router)
app.include_router(incidents.router)
app.include_router(system.router)
