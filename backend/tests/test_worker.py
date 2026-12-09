from app.worker.celery_app import celery_app, heartbeat


def test_celery_is_configured_for_safe_json_tasks() -> None:
    conf = celery_app.conf
    assert conf.task_serializer == "json"
    assert conf.accept_content == ["json"]
    assert conf.enable_utc is True
    assert conf.task_acks_late is True
    assert "heartbeat" in conf.beat_schedule


def test_heartbeat_task_runs() -> None:
    assert heartbeat.apply().get() == "ok"
