"""Celery application: provider syncs (app/integrations/tasks.py) and, later, intelligence jobs.

Run locally:
    celery -A app.worker.celery_app worker --loglevel=INFO
    celery -A app.worker.celery_app beat --loglevel=INFO
"""

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "cairn",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.integrations.tasks"],
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    result_expires=3600,
    beat_schedule={
        "heartbeat": {"task": "cairn.heartbeat", "schedule": 300.0},
        # Queues a sync for every integration whose last attempt is older than the interval.
        "sync-due": {"task": "cairn.sync_due", "schedule": 900.0},
    },
)


@celery_app.task(name="cairn.heartbeat")  # type: ignore[untyped-decorator]
def heartbeat() -> str:
    """Proves the broker, worker and beat are wired together."""
    return "ok"
