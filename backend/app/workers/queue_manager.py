"""Unified Queue Manager supporting Redis/Celery and a Multi-Worker Local Pool.

Provides backpressure (QUEUE_MAX_DEPTH), dead-letter queue (DLQ), retries,
worker utilization telemetry, and graceful shutdown.
"""

from collections import deque
import json
import os
import queue
import threading
import time
from typing import Optional
import redis

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.database.session import SyncSessionLocal
from app.models.entities import Conversation
from app.services.evaluation_pipeline import evaluate_conversation_sync

logger = get_logger(__name__)

DLQ_REDIS_KEY = "yubi:dlq:evaluations"
QUEUE_REDIS_KEY = "yubi:queue:evaluations"


class QueueBackpressureError(Exception):
    """Raised when queue depth reaches QUEUE_MAX_DEPTH."""


class LocalWorkerPool:
    """Multi-threaded background worker pool for zero-dependency local dev & testing."""

    def __init__(self, num_workers: int = 4, max_depth: int = 50000):
        self.num_workers = num_workers
        self.max_depth = max_depth
        self._queue: queue.Queue[tuple[str, int]] = queue.Queue(maxsize=max_depth)
        self._dlq: deque[dict] = deque(maxlen=5000)
        self._stop_event = threading.Event()
        self._threads: list[threading.Thread] = []
        self._active_workers = 0
        self._lock = threading.Lock()
        self._started = False
        self._processed_total = 0

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._stop_event.clear()
            self._threads = []
            for idx in range(self.num_workers):
                t = threading.Thread(
                    target=self._worker_loop,
                    name=f"safety-worker-{idx}",
                    daemon=True,
                )
                t.start()
                self._threads.append(t)
            self._started = True
            logger.info("local_worker_pool_started", workers=self.num_workers)

    def stop(self, timeout_sec: float = 5.0) -> None:
        with self._lock:
            if not self._started:
                return
            self._stop_event.set()
            threads = list(self._threads)
            self._started = False
        for t in threads:
            t.join(timeout=timeout_sec)
        logger.info("local_worker_pool_stopped")

    def enqueue(self, conversation_id: str) -> None:
        if self._queue.qsize() >= self.max_depth:
            raise QueueBackpressureError(f"Queue depth reached limit ({self.max_depth})")
        try:
            self._queue.put_nowait((conversation_id, 0))
        except queue.Full as exc:
            raise QueueBackpressureError(f"Queue depth reached limit ({self.max_depth})") from exc

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                conversation_id, attempt = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue

            with self._lock:
                self._active_workers += 1
            try:
                evaluate_conversation_sync(conversation_id)
                with self._lock:
                    self._processed_total += 1
            except Exception as exc:
                if attempt < 2:
                    logger.warning(
                        "local_worker_retry",
                        conversation_id=conversation_id,
                        attempt=attempt + 1,
                        error=str(exc),
                    )
                    time.sleep(0.05 * (attempt + 1))
                    try:
                        self._queue.put_nowait((conversation_id, attempt + 1))
                    except queue.Full:
                        self.push_dlq(conversation_id, str(exc))
                else:
                    self.push_dlq(conversation_id, str(exc))
            finally:
                with self._lock:
                    self._active_workers = max(0, self._active_workers - 1)
                self._queue.task_done()

    def push_dlq(self, conversation_id: str, reason: str) -> None:
        self._dlq.append(
            {
                "conversation_id": conversation_id,
                "reason": reason,
                "timestamp": time.time(),
            }
        )
        try:
            with SyncSessionLocal() as db:
                conv = db.get(Conversation, conversation_id)
                if conv:
                    conv.status = "DLQ"
                    db.commit()
        except Exception as db_exc:
            logger.error("dlq_status_persist_failed", conversation_id=conversation_id, error=str(db_exc))
        logger.error("moved_to_dlq", conversation_id=conversation_id, reason=reason)

    def stats(self) -> dict:
        with self._lock:
            active = self._active_workers
            util = round((active / self.num_workers) * 100.0, 2) if self.num_workers else 0.0
            return {
                "mode": "local_worker_pool",
                "queue_depth": self._queue.qsize(),
                "dlq_depth": len(self._dlq),
                "total_workers": self.num_workers,
                "active_workers": active,
                "worker_utilization": util,
                "processed_total": self._processed_total,
            }

    def list_dlq(self) -> list[dict]:
        return list(self._dlq)


_local_pool: Optional[LocalWorkerPool] = None


def get_local_pool(settings: Optional[Settings] = None) -> LocalWorkerPool:
    global _local_pool
    if _local_pool is None:
        cfg = settings or get_settings()
        num_workers = int(os.getenv("LOCAL_WORKERS", "4"))
        _local_pool = LocalWorkerPool(num_workers=max(1, num_workers), max_depth=cfg.QUEUE_MAX_DEPTH)
    return _local_pool


def push_to_dlq_sync(conversation_id: str, reason: str) -> None:
    cfg = get_settings()
    if cfg.USE_INMEMORY_QUEUE:
        get_local_pool(cfg).push_dlq(conversation_id, reason)
        return
    try:
        r = redis.Redis.from_url(cfg.REDIS_URL, decode_responses=True, socket_timeout=2.0)
        r.lpush(DLQ_REDIS_KEY, json.dumps({"conversation_id": conversation_id, "reason": reason}))
    except Exception as exc:
        logger.error("redis_dlq_push_failed", conversation_id=conversation_id, error=str(exc))
    with SyncSessionLocal() as db:
        conv = db.get(Conversation, conversation_id)
        if conv:
            conv.status = "DLQ"
            db.commit()


class QueueManager:
    """Facade routing tasks either to Redis/Celery or the local worker pool."""

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()

    def enqueue_evaluation(self, conversation_id: str) -> str:
        if self.settings.USE_INMEMORY_QUEUE:
            pool = get_local_pool(self.settings)
            if not pool._started:
                pool.start()
            pool.enqueue(conversation_id)
            return "local_queue"

        # Redis + Celery mode with backpressure check
        try:
            client = redis.Redis.from_url(self.settings.REDIS_URL, decode_responses=True, socket_timeout=2.0)
            depth = client.llen("safety_evaluations")
            if depth >= self.settings.QUEUE_MAX_DEPTH:
                raise QueueBackpressureError(f"Redis queue depth {depth} >= {self.settings.QUEUE_MAX_DEPTH}")
            from app.workers.celery_app import evaluate_conversation_task

            evaluate_conversation_task.delay(conversation_id)
            return "celery_redis"
        except QueueBackpressureError:
            raise
        except Exception as exc:
            logger.error("redis_enqueue_failed", conversation_id=conversation_id, error=str(exc))
            raise RuntimeError(f"Message queue unavailable: {exc}") from exc

    def get_queue_stats(self) -> dict:
        if self.settings.USE_INMEMORY_QUEUE:
            return get_local_pool(self.settings).stats()
        try:
            client = redis.Redis.from_url(self.settings.REDIS_URL, decode_responses=True, socket_timeout=1.5)
            q_depth = int(client.llen("safety_evaluations"))
            dlq_depth = int(client.llen(DLQ_REDIS_KEY))
            return {
                "mode": "redis_celery",
                "queue_depth": q_depth,
                "dlq_depth": dlq_depth,
                "total_workers": 4,
                "active_workers": min(4, q_depth),
                "worker_utilization": round(min(100.0, (q_depth / 4.0) * 100.0), 2) if q_depth else 0.0,
                "redis_connected": True,
            }
        except Exception as exc:
            return {
                "mode": "redis_celery",
                "queue_depth": 0,
                "dlq_depth": 0,
                "total_workers": 0,
                "active_workers": 0,
                "worker_utilization": 0.0,
                "redis_connected": False,
                "error": str(exc),
            }

    def get_dlq_items(self) -> list[dict]:
        if self.settings.USE_INMEMORY_QUEUE:
            return get_local_pool(self.settings).list_dlq()
        try:
            client = redis.Redis.from_url(self.settings.REDIS_URL, decode_responses=True, socket_timeout=1.5)
            raw = client.lrange(DLQ_REDIS_KEY, 0, 100)
            return [json.loads(item) for item in raw]
        except Exception:
            return []
