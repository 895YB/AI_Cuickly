"""Inventory and Asset Graph for demo workspaces (labelled DEMO in the UI).

Built from the same invented ledger as the demo Overview and Cost pages, so the totals agree.
The provider-side structure is invented too, with generic names: each provider has a
"<provider> production" workspace holding one key per Cairn project, and a "<provider>
sandbox" workspace with a shared key that carries the spend no project claims (Unattributed).
Names include the provider so they stay distinct in the graph, where only names are shown.
"""

from __future__ import annotations

import hashlib
import itertools
import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal

from app.insights.inventory import (
    AssetRow,
    GraphEdge,
    GraphNode,
    GraphOut,
    InventoryOut,
    ModelRow,
)
from app.insights.overview import _usd
from app.spend.ledger import Ledger, demo_ledger

ZERO = Decimal(0)
CENT = Decimal("0.01")
SCOPE_KIND = {"OpenAI": "project", "Anthropic": "workspace", "Google": "project"}
TOKENS_PER_REQUEST = 1_800  # invented, to give the demo a request count


def _hint(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:4]


def _id(*parts: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, "cairn-demo-asset/" + "/".join(parts))


def _slug(name: str) -> str:
    return "-".join(name.lower().split())


def _where(provider: str, project: str | None) -> tuple[str, str]:
    """(workspace, key) that the demo spend of this provider and project goes through."""
    tag = _slug(provider)
    if project is None:
        return f"{provider} sandbox", f"shared-dev-{tag}"
    return f"{provider} production", f"{_slug(project)}-{tag}"


def _usage(seed: str, start: date, end: date, today: date) -> Ledger:
    ledger = demo_ledger(seed, start, end, today)
    ledger.lines = [x for x in ledger.lines if x.source == "usage" and start <= x.day <= end]
    ledger.tokens = [t for t in ledger.tokens if start <= t.day <= end]
    return ledger


def demo_graph(seed: str, start: date, end: date, today: date) -> GraphOut:
    ledger = _usage(seed, start, end, today)
    spend: dict[tuple[str, str | None, str], Decimal] = defaultdict(Decimal)
    for line in ledger.lines:
        spend[(line.provider, line.project_id, line.model or "Other charges")] += line.cost

    nodes: dict[str, GraphNode] = {}
    node_spend: dict[str, Decimal] = defaultdict(Decimal)
    edge_spend: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    total = ZERO

    def node(node_id: str, column: int, label: str, detail: str | None = None) -> str:
        nodes.setdefault(
            node_id, GraphNode(id=node_id, column=column, label=label, detail=detail, spend="0")
        )
        return node_id

    for (provider, project_id, model), exact in spend.items():
        # Whole cents per path, so every column adds up to the total exactly.
        amount = exact.quantize(CENT)
        if amount == 0:
            continue
        total += amount
        project = ledger.directory.projects.get(project_id) if project_id else None
        workspace, key = _where(provider, project)
        path = [
            node(f"i:{provider}", 0, provider, "Demo"),
            node(f"s:{provider}:{workspace}", 1, workspace, SCOPE_KIND.get(provider, "project")),
            node(f"k:{provider}:{key}", 2, key, f"…{_hint(seed, provider, key)}"),
            node(f"m:{provider}:{model}", 3, model),
            node(f"p:{project_id or 'unattributed'}", 4, project or "Unattributed"),
        ]
        for node_id in path:
            node_spend[node_id] += amount
        for source, target in itertools.pairwise(path):
            edge_spend[(source, target)] += amount

    for node_id, amount in node_spend.items():
        nodes[node_id].spend = _usd(amount)
    return GraphOut(
        evidence="demo" if nodes else "none",
        start=start,
        end=end,
        total=_usd(total),
        nodes=sorted(nodes.values(), key=lambda n: (n.column, -node_spend[n.id])),
        edges=[
            GraphEdge(source=s, target=t, spend=_usd(a))
            for (s, t), a in sorted(edge_spend.items(), key=lambda kv: -kv[1])
        ],
    )


def demo_inventory(seed: str, start: date, end: date, today: date) -> InventoryOut:
    ledger = _usage(seed, start, end, today)
    model_spend: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    days: dict[tuple[str, str], list[date]] = defaultdict(list)
    scope_spend: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    key_spend: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    key_project: dict[tuple[str, str], str | None] = {}
    for line in ledger.lines:
        model = line.model or "Other charges"
        model_spend[(line.provider, model)] += line.cost
        if line.cost:
            days[(line.provider, model)].append(line.day)
        project = ledger.directory.projects.get(line.project_id) if line.project_id else None
        workspace, key = _where(line.provider, project)
        scope_spend[(line.provider, workspace)] += line.cost
        key_spend[(line.provider, key)] += line.cost
        key_project[(line.provider, key)] = project
    tokens: dict[tuple[str, str, str], int] = defaultdict(int)
    for t in ledger.tokens:
        tokens[(t.provider, t.model, t.token_type)] += t.tokens

    models = []
    for (provider, model), amount in sorted(model_spend.items(), key=lambda kv: -kv[1]):
        if not days[(provider, model)]:
            continue
        inp, out, cache = (tokens[(provider, model, k)] for k in ("input", "output", "cache_read"))
        models.append(
            ModelRow(
                provider=provider,
                model=model,
                spend=_usd(amount),
                input_tokens=inp,
                output_tokens=out,
                cache_tokens=cache,
                requests=(inp + out) // TOKENS_PER_REQUEST,
                first_seen=min(days[(provider, model)]),
                last_seen=max(days[(provider, model)]),
            )
        )

    assets = []
    for (provider, workspace), amount in sorted(scope_spend.items()):
        projects = sorted(
            {p for (pv, k), p in key_project.items() if pv == provider and p}
            if workspace.endswith(" production")
            else set()
        )
        assets.append(
            AssetRow(
                id=_id(seed, provider, workspace),
                provider=provider,
                integration="Demo",
                kind=SCOPE_KIND.get(provider, "project"),
                name=workspace,
                external_id=f"demo_{_slug(provider)}_{_slug(workspace)}",
                hint=None,
                status="active",
                discovered=True,  # listed by the (invented) provider
                spend=_usd(amount),
                project=", ".join(projects) if projects else None,
            )
        )
    for (provider, key), amount in sorted(key_spend.items()):
        assets.append(
            AssetRow(
                id=_id(seed, provider, key),
                provider=provider,
                integration="Demo",
                kind="api_key",
                name=key,
                external_id=f"demo_key_{_hint(seed, provider, key, 'id')}",
                hint=_hint(seed, provider, key),
                status="active",
                discovered=True,  # listed by the (invented) provider
                spend=_usd(amount),
                project=key_project[(provider, key)],
            )
        )
    return InventoryOut(
        evidence="demo" if models else "none", start=start, end=end, models=models, assets=assets
    )
