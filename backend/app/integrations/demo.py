"""Integrations for demo workspaces (labelled DEMO in the UI).

Built from the same invented ledger as the demo Overview, Cost and Visibility pages, so the
30-day spend agrees with them, and from the demo adoption data for GitHub Copilot's seats.
Nothing here is stored: a demo workspace cannot connect, sync, rotate or delete anything, and
its integrations are not database rows. Real organizations never see this module's output.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from app.insights.demo_assets import demo_inventory
from app.integrations.connectors import PROVIDER_NAMES, PROVIDER_STATUS
from app.spend.ledger import demo_ledger

ZERO = Decimal(0)
CENT = Decimal("0.01")
# Demo ledger provider name -> connector, with its settings shown on the page (invented, generic).
CONNECTORS: dict[str, tuple[str, dict[str, str]]] = {
    "OpenAI": ("openai", {}),
    "Anthropic": ("anthropic", {}),
    "Google": (
        "google_vertex",
        {"table": "demo-billing.billing_export.gcp_billing_export_v1_DEMO"},
    ),
}
SYNC_MINUTES = 60
RECONCILE_DAYS = 3  # each sync re-reads the last 3 days and reconciles that window


def _id(seed: str, *parts: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, "cairn-demo-integration/" + "/".join((seed, *parts)))


def _usd(amount: Decimal) -> str:
    return str(amount.quantize(CENT))


def _last_sync(seed: str, provider: str, now: datetime) -> datetime:
    """A recent, stable-looking sync time: the latest hourly slot for this integration."""
    offset = timedelta(minutes=int(_id(seed, provider).int % SYNC_MINUTES))
    hour = now.replace(minute=0, second=0, microsecond=0) + offset
    return hour if hour <= now else hour - timedelta(minutes=SYNC_MINUTES)


def _spend(seed: str, start: date, end: date, today: date) -> dict[str, dict[date, Decimal]]:
    ledger = demo_ledger(seed, start, end, today)
    out: dict[str, dict[date, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for line in ledger.lines:
        if line.source == "usage" and start <= line.day <= end:
            out[line.provider][line.day] += line.cost
    return out


def demo_integrations(seed: str, now: datetime) -> list[dict[str, object]]:
    """Fields of IntegrationOut for each demo integration (the router builds the models)."""
    today = now.date()
    data_through = today - timedelta(days=1)
    since = today - timedelta(days=29)
    window_start = today - timedelta(days=RECONCILE_DAYS)
    spend = _spend(seed, min(since, window_start), today, today)
    connected = datetime.combine(today - timedelta(days=120), time(9, 30), tzinfo=UTC)
    out: list[dict[str, object]] = []
    for ledger_name, (provider, config) in CONNECTORS.items():
        by_day = spend.get(ledger_name, {})
        window = sum((v for d, v in by_day.items() if window_start <= d <= data_through), ZERO)
        last = _last_sync(seed, provider, now)
        out.append(
            dict(
                id=_id(seed, provider),
                provider=provider,
                name=f"{PROVIDER_NAMES[provider]} (demo)",
                config=config,
                account=None,
                seats=None,
                credential_hint=_id(seed, provider, "hint").hex[:4],
                spend_30d=_usd(sum((v for d, v in by_day.items() if d >= since), ZERO)),
                reconciliation=dict(
                    window_start=window_start,
                    window_end=data_through,
                    provider_total=_usd(window),
                    cairn_total=_usd(window),
                    difference_pct="0.000",
                    within_tolerance=True,
                ),
                last=last,
            )
        )
    # Imported here: app.adoption imports the integrations router, which imports this module.
    from app.adoption.demo import demo_adoption

    adoption = demo_adoption(seed, today - timedelta(days=27), today, today)
    copilot = "github_copilot"
    out.append(
        dict(
            id=_id(seed, copilot),
            provider=copilot,
            name=f"{PROVIDER_NAMES[copilot]} (demo)",
            config={},
            account="demo-org",
            seats=adoption.seats.total if adoption.seats else 0,
            credential_hint=_id(seed, copilot, "hint").hex[:4],
            spend_30d="0.00",  # billed per seat; GitHub reports no seat price
            reconciliation=None,
            last=_last_sync(seed, copilot, now),
        )
    )
    for item in out:
        synced = item.pop("last")
        provider = str(item["provider"])
        item.update(
            provider_name=PROVIDER_NAMES[provider],
            provider_status=PROVIDER_STATUS[provider],
            status="active",
            health="healthy",
            sync_from=today - timedelta(days=90),
            data_through=data_through,
            last_attempt_at=synced,
            last_success_at=synced,
            last_error=None,
            provider_refreshed_at=None,
            created_at=connected,
            held_out_rows=0,
        )
    return out


def demo_runs(
    seed: str, integration_id: uuid.UUID, now: datetime
) -> list[dict[str, object]] | None:
    """The last day of hourly syncs for one demo integration, or None if the id is not one."""
    match = next((i for i in demo_integrations(seed, now) if i["id"] == integration_id), None)
    if match is None:
        return None
    reconciliation = match["reconciliation"]
    last = match["last_success_at"]
    assert isinstance(last, datetime)
    today = now.date()
    runs = []
    for n in range(20):
        started = last - timedelta(minutes=SYNC_MINUTES * n)
        totals = reconciliation if isinstance(reconciliation, dict) else None
        runs.append(
            dict(
                id=_id(seed, str(integration_id), "run", str(n)),
                trigger="schedule",
                status="succeeded",
                window_start=today - timedelta(days=RECONCILE_DAYS),
                window_end=today - timedelta(days=1),
                created_at=started,
                finished_at=started + timedelta(seconds=20 + n % 7 * 3),
                raw_records=0,  # nothing is stored for a demo workspace
                fact_rows=0,
                held_out_rows=0,
                provider_total=totals["provider_total"] if totals else None,
                cairn_total=totals["cairn_total"] if totals else None,
                error_class=None,
                error_message=None,
            )
        )
    return runs


def demo_entities(seed: str, now: datetime) -> list[dict[str, object]]:
    """Provider projects, workspaces and keys: the same invented ones Visibility lists."""
    today = now.date()
    since = today - timedelta(days=29)
    inventory = demo_inventory(seed, since, today, today)
    out = []
    for asset in inventory.assets:
        provider, _ = CONNECTORS[asset.provider]
        out.append(
            dict(
                id=asset.id,
                integration_id=_id(seed, provider),
                provider=provider,
                kind=asset.kind,
                external_id=asset.external_id,
                name=asset.name,
                parent_external_id=None,
                status=asset.status,
                hint=asset.hint,
                discovered=asset.discovered,
                last_seen_at=datetime.combine(today, time(0), tzinfo=UTC),
                spend_30d=asset.spend,
                project_id=None,  # demo projects are names in the invented directory
                project_name=asset.project,
            )
        )
    return out
