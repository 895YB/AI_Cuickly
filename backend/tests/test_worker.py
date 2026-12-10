from datetime import datetime

import fakeredis
import pytest

from app.worker import celery_app as worker
from app.worker.celery_app import celery_app, heartbeat


def test_celery_is_configured_for_safe_json_tasks() -> None:
    conf = celery_app.conf
    assert conf.task_serializer == "json"
    assert conf.accept_content == ["json"]
    assert conf.enable_utc is True
    assert conf.task_acks_late is True
    assert "heartbeat" in conf.beat_schedule


def test_tasks_are_bounded_and_survive_worker_loss() -> None:
    conf = celery_app.conf
    # A stuck provider call is killed, and before the sync lock (30 minutes) expires.
    assert 0 < conf.task_soft_time_limit < conf.task_time_limit < 30 * 60
    # The broker must not redeliver a task that is still allowed to run.
    assert conf.broker_transport_options["visibility_timeout"] > conf.task_time_limit
    assert conf.task_reject_on_worker_lost is True
    assert conf.worker_max_tasks_per_child > 0


def test_heartbeat_task_runs_and_records_when(monkeypatch: pytest.MonkeyPatch) -> None:
    server = fakeredis.FakeServer()
    monkeypatch.setattr(
        worker.Redis, "from_url", lambda *a, **k: fakeredis.FakeRedis(server=server)
    )
    assert heartbeat.apply().get() == "ok"
    stored = fakeredis.FakeRedis(server=server).get(worker.HEARTBEAT_KEY)
    assert stored is not None
    assert datetime.fromisoformat(stored.decode()).tzinfo is not None
