import pytest


async def test_redis_check_with_fake_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    import fakeredis

    from app.api import health

    monkeypatch.setattr(health, "get_redis", lambda: fakeredis.FakeAsyncRedis())
    assert await health.check_redis() is None
