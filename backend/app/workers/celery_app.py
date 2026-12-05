"""Celery application and distributed evaluation tasks for Redis-backed workers."""

from celery import Celery
from celery.signals import worker_shutting_down

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger

settings = get_settings()
configure_logging(settings.LOG_LEVEL)
logger = get_logger(__name__)

celery_app = Celery(
    "yubi_safety_workers",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=4,
    task_default_queue="safety_evaluations",
    broker_connection_retry_on_startup=True,
)


@worker_shutting_down.connect
def _on_worker_shutdown(**_kwargs):
    logger.info("celery_worker_graceful_shutdown")


@celery_app.task(
    bind=True,
    name="evaluate_conversation_task",
    max_retries=3,
    default_retry_delay=2,
)
def evaluate_conversation_task(self, conversation_id: str) -> dict:
    """Execute evaluation pipeline with exponential retry and Redis DLQ fallback."""
    from app.services.evaluation_pipeline import evaluate_conversation_sync
    from app.workers.queue_manager import push_to_dlq_sync

    try:
        eval_id = evaluate_conversation_sync(conversation_id)
        return {"status": "EVALUATED", "conversation_id": conversation_id, "evaluation_id": eval_id}
    except Exception as exc:
        retry_num = self.request.retries
        if retry_num >= self.max_retries:
            push_to_dlq_sync(conversation_id, reason=str(exc))
            return {"status": "DLQ", "conversation_id": conversation_id, "error": str(exc)}
        countdown = 2 ** (retry_num + 1)
        raise self.retry(exc=exc, countdown=countdown)
