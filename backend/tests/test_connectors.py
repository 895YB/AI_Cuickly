"""Connectors against in-process fakes of the provider APIs: paging, retries, error mapping and
exact money. (Live behaviour is verified separately against real accounts.)"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.integrations.connectors import NORMALIZERS
from app.integrations.connectors import openai as openai_mod
from app.integrations.connectors.anthropic import AnthropicConnector
from app.integrations.connectors.base import (
    AuthFailed,
    ConnectorError,
    MissingPermission,
    chunks,
    provider_detail,
)
from app.integrations.connectors.openai import OpenAIConnector
from app.integrations.normalize import canonical_model
from tests.fakes import (
    ANTHROPIC_DAILY_TOTAL_USD,
    ANTHROPIC_KEY,
    OPENAI_DAILY_TOTAL,
    OPENAI_KEY,
    FakeAnthropic,
    FakeOpenAI,
)

TODAY = datetime.now(UTC).date()


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waits: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(openai_mod, "_sleep", fake_sleep)
    return waits


def test_canonical_model_strips_snapshot_dates() -> None:
    assert canonical_model("gpt-4o-2024-08-06") == "gpt-4o"
    assert canonical_model("claude-3-5-sonnet-20241022") == "claude-3-5-sonnet"
    assert canonical_model("claude-opus-5-5") == "claude-opus-5-5"
    assert canonical_model("  ") is None and canonical_model(None) is None


def test_chunks_cover_the_range_exactly() -> None:
    start = TODAY - timedelta(days=99)
    parts = list(chunks(start, TODAY))
    assert parts[0][0] == start and parts[-1][1] == TODAY
    assert all((b - a).days < 31 for a, b in parts)
    assert sum((b - a).days + 1 for a, b in parts) == 100


# ---------- OpenAI


async def test_openai_reads_costs_and_usage_across_pages() -> None:
    fake = FakeOpenAI()
    conn = OpenAIConnector(OPENAI_KEY, transport=fake.transport())
    start = TODAY - timedelta(days=6)
    rows = [r async for r in conn.fetch(start, TODAY)]
    await conn.aclose()
    costs = [r for r in rows if r.kind == "cost"]
    usage = [r for r in rows if r.kind == "usage"]
    days = {r.day for r in costs}
    assert days == {start + timedelta(days=i) for i in range(7)}
    assert len(costs) == 7 * 4 and len(usage) == 7 * 2
    assert any("page=3" in c for c in fake.calls)  # more than one page was read
    assert len({r.record_hash for r in rows}) == len(rows)


async def test_openai_money_is_exact() -> None:
    conn = OpenAIConnector(OPENAI_KEY, transport=FakeOpenAI().transport())
    rows = [r async for r in conn.fetch(TODAY - timedelta(days=9), TODAY)]
    total = await conn.provider_total(TODAY - timedelta(days=9), TODAY)
    await conn.aclose()
    facts = [NORMALIZERS["openai"](r.kind, r.day, r.payload) for r in rows]
    summed = sum((f.cost_usd for f in facts if f.kind == "cost" and f.cost_usd), Decimal(0))
    # 0.1 + 0.2 + 1.005 + 0.3 per day, with no float drift.
    assert summed == OPENAI_DAILY_TOTAL * 10 == Decimal("16.050")
    assert total == summed


def test_openai_normalizes_line_items_and_tokens() -> None:
    cost = NORMALIZERS["openai"](
        "cost",
        TODAY,
        {
            "amount": {"value": "0.2", "currency": "usd"},
            "line_item": "gpt-4o-2024-08-06, output",
            "project_id": "proj_a",
            "api_key_id": "key_1",
        },
    )
    assert (
        cost.model == "gpt-4o" and cost.scope_kind == "project" and cost.cost_usd == Decimal("0.2")
    )
    tool = NORMALIZERS["openai"](
        "cost",
        TODAY,
        {"amount": {"value": "0.3", "currency": "usd"}, "line_item": "web search tool calls"},
    )
    assert tool.model is None and tool.line_item == "web search tool calls"
    usage = NORMALIZERS["openai"](
        "usage",
        TODAY,
        {
            "model": "o3",
            "input_tokens": 1000,
            "input_cached_tokens": 200,
            "output_tokens": 50,
            "num_model_requests": 3,
        },
    )
    assert (usage.input_tokens, usage.cache_read_tokens, usage.output_tokens) == (800, 200, 50)


def test_non_usd_rows_are_flagged_never_converted() -> None:
    row = NORMALIZERS["openai"](
        "cost", TODAY, {"amount": {"value": "5", "currency": "eur"}, "line_item": "x"}
    )
    assert row.usd is False and row.cost_usd == Decimal("5")


async def test_openai_retries_after_rate_limit(no_sleep: list[float]) -> None:
    conn = OpenAIConnector(OPENAI_KEY, transport=FakeOpenAI(rate_limit_once=True).transport())
    await conn.validate()
    await conn.aclose()
    assert no_sleep == [1.0]  # honoured Retry-After


@pytest.mark.parametrize(
    ("key", "error"),
    [("sk-wrong-000000000000", AuthFailed), ("sk-proj-not-admin-000000", MissingPermission)],
)
async def test_openai_errors_are_explained(key: str, error: type[Exception]) -> None:
    conn = OpenAIConnector(key, transport=FakeOpenAI().transport())
    with pytest.raises(error) as info:
        await conn.validate()
    await conn.aclose()
    assert key not in str(info.value)


async def test_openai_discovers_projects_and_keys() -> None:
    conn = OpenAIConnector(OPENAI_KEY, transport=FakeOpenAI().transport())
    found = await conn.discover()
    await conn.aclose()
    kinds = {(e.kind, e.external_id, e.parent_external_id) for e in found}
    assert ("project", "proj_a", None) in kinds and ("api_key", "key_2", "proj_b") in kinds


async def test_openai_explains_a_bad_request_without_the_key() -> None:
    import httpx

    def bad(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": f"Invalid value for 'start_time'.\n Key {OPENAI_KEY} sk-other-123456789"
                }
            },
        )

    conn = OpenAIConnector(OPENAI_KEY, transport=httpx.MockTransport(bad))
    with pytest.raises(ConnectorError) as info:
        await conn.validate()
    await conn.aclose()
    message = info.value.message
    assert message.startswith("OpenAI rejected the request (400). OpenAI said: Invalid value")
    assert OPENAI_KEY not in message and "sk-other" not in message and "\n" not in message


async def test_openai_falls_back_when_key_grouping_is_unavailable() -> None:
    fake = FakeOpenAI(no_key_grouping=True)
    conn = OpenAIConnector(OPENAI_KEY, transport=fake.transport())
    start = TODAY - timedelta(days=40)  # two 31-day chunks
    rows = [r async for r in conn.fetch(start, TODAY)]
    total = await conn.provider_total(start, TODAY)
    await conn.aclose()
    facts = [NORMALIZERS["openai"](r.kind, r.day, r.payload) for r in rows]
    cost = sum((f.cost_usd for f in facts if f.kind == "cost" and f.cost_usd), Decimal(0))
    assert cost == total == OPENAI_DAILY_TOTAL * 41  # nothing lost without the key split
    assert all(f.api_key_id is None for f in facts if f.kind == "cost")
    assert conn.key_grouping_unavailable
    refused = [c for c in fake.calls if "api_key_id" in c]
    assert len(refused) == 2  # asked once per endpoint, then remembered


def test_provider_detail_is_bounded_and_tolerant() -> None:
    assert provider_detail(None, "x") == ""
    assert provider_detail({"error": "plain text"}, "x") == "plain text"
    assert provider_detail({"message": "m" * 1000}, "x") == "m" * 300


# ---------- Anthropic


async def test_anthropic_reads_cents_as_dollars_exactly() -> None:
    conn = AnthropicConnector(ANTHROPIC_KEY, transport=FakeAnthropic().transport())
    start, end = TODAY - timedelta(days=5), TODAY
    rows = [r async for r in conn.fetch(start, end)]
    total = await conn.provider_total(start, end)
    await conn.aclose()
    facts = [NORMALIZERS["anthropic"](r.kind, r.day, r.payload) for r in rows]
    cost = sum((f.cost_usd for f in facts if f.kind == "cost" and f.cost_usd), Decimal(0))
    # Today is excluded: daily buckets end at the last UTC midnight.
    assert {r.day for r in rows} == {start + timedelta(days=i) for i in range(5)}
    assert cost == ANTHROPIC_DAILY_TOTAL_USD * 5 == Decimal("1624.783945")
    assert total == cost
    assert conn.data_refreshed_at is not None
    usage = next(f for f in facts if f.kind == "usage")
    assert (usage.input_tokens, usage.cache_write_tokens, usage.cache_read_tokens) == (
        10000,
        500,
        2000,
    )
    assert usage.scope_kind == "workspace" and usage.api_key_id == "apikey_a"


async def test_anthropic_errors_are_explained() -> None:
    for key, error in [
        ("sk-ant-wrong-00000000", AuthFailed),
        ("sk-ant-api03-not-admin-0000", MissingPermission),
    ]:
        conn = AnthropicConnector(key, transport=FakeAnthropic().transport())
        with pytest.raises(error):
            await conn.validate()
        await conn.aclose()


async def test_anthropic_explains_a_bad_request_without_the_key() -> None:
    import httpx2

    def bad(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            400,
            json={
                "type": "error",
                "error": {
                    "type": "invalid_request_error",
                    "message": f"starting_at is too early ({ANTHROPIC_KEY})",
                },
            },
        )

    conn = AnthropicConnector(ANTHROPIC_KEY, transport=httpx2.MockTransport(bad))
    with pytest.raises(ConnectorError) as info:
        await conn.validate()
    await conn.aclose()
    assert "Anthropic said: starting_at is too early" in info.value.message
    assert ANTHROPIC_KEY not in info.value.message


async def test_anthropic_discovers_workspaces_and_keys() -> None:
    conn = AnthropicConnector(ANTHROPIC_KEY, transport=FakeAnthropic().transport())
    found = await conn.discover()
    await conn.aclose()
    key = next(e for e in found if e.kind == "api_key")
    assert key.parent_external_id == "wrkspc_1" and key.hint == "igAA"
    assert {e.name for e in found if e.kind == "workspace"} == {"Production", "Research"}


def test_worker_entry_point_resolves_every_foreign_key() -> None:
    """The Celery worker imports only app.integrations.tasks. Every table a sync writes must
    still resolve its foreign keys there, or the first real sync fails."""
    import subprocess
    import sys

    code = (
        "import app.integrations.tasks\n"
        "from app.core.db import Base\n"
        "for t in Base.metadata.tables.values():\n"
        "    for fk in t.foreign_keys:\n"
        "        fk.column\n"
    )
    result = subprocess.run(  # noqa: S603 - constant code, our own interpreter
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr[-500:]
