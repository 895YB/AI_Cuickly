"""Celery application: provider syncs (app/integrations/tasks.py) and, later, intelligence jobs.

Run locally:
    celery -A app.worker.celery_app worker --loglevel=INFO
    celery -A app.worker.celery_app beat --loglevel=INFO
"""

from datetime import UTC, datetime

from celery import Celery
from celery.schedules import crontab
from redis import Redis

from app.core.config import get_settings

settings = get_settings()
HEARTBEAT_KEY = "cairn:jobs:heartbeat"  # read by /healthz/jobs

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
    # A task whose worker dies (OOM, node loss) is redelivered instead of being lost. Safe
    # here: syncs replace their window and alerts are de-duplicated.
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    result_expires=3600,
    # A stuck provider call cannot hold a worker slot forever.
    task_time_limit=settings.task_time_limit_s,
    task_soft_time_limit=settings.task_time_limit_s - 60,
    # Unacknowledged tasks return to the queue after this; longer than any task may run.
    broker_transport_options={"visibility_timeout": settings.task_time_limit_s + 600},
    broker_connection_retry_on_startup=True,
    worker_cancel_long_running_tasks_on_connection_loss=True,
    # Restart a worker process after this many tasks, bounding slow memory growth.
    worker_max_tasks_per_child=200,
    beat_schedule={
        "heartbeat": {"task": "cairn.heartbeat", "schedule": 300.0},
        # Queues a sync for every integration whose last attempt is older than the interval.
        "sync-due": {"task": "cairn.sync_due", "schedule": 900.0},
        # Deletes data past its retention period (app/integrations/tasks.py: purge_expired).
        "purge-expired": {"task": "cairn.purge_expired", "schedule": crontab(hour=3, minute=30)},
        # Public demo: deletes expired guest accounts and their workspaces (purge_guests).
        "purge-guests": {"task": "cairn.purge_guests", "schedule": crontab(minute=15)},
    },
)


@celery_app.task(name="cairn.heartbeat")  # type: ignore[untyped-decorator]
def heartbeat() -> str:
    """Proves the broker, worker and beat are wired together, and records when it last ran
    so /healthz/jobs can report a stopped worker or beat."""
    client = Redis.from_url(get_settings().redis_url, socket_timeout=5)
    try:
        client.set(HEARTBEAT_KEY, datetime.now(UTC).isoformat(), ex=24 * 3600)
    finally:
        client.close()
    return "ok"
