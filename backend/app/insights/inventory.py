"""AI inventory and the Asset Graph, both read from measured facts.

The Asset Graph follows spend along one path per fact row:
    provider -> workspace/project -> API key -> model -> Cairn project (or Unattributed)
so every column of the graph adds up to the same total.
"""

from __future__ import annotations

import itertools
import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.directory.models import Project
from app.insights.overview import _usd
from app.integrations.connectors import PROVIDER_NAMES
from app.integrations.models import ExternalEntity, Integration, UsageFact

ZERO = Decimal(0)


class ModelRow(BaseModel):
    provider: str
    model: str
    spend: str
    input_tokens: int
    output_tokens: int
    cache_tokens: int
    requests: int
    first_seen: date
    last_seen: date


class AssetRow(BaseModel):
    id: uuid.UUID
    provider: str
    integration: str
    kind: str
    name: str
    external_id: str
    hint: str | None
    status: str | None
    discovered: bool
    spend: str
    project: str | None


class InventoryOut(BaseModel):
    evidence: str  # measured | none
    currency: str = "USD"
    start: date
    end: date
    models: list[ModelRow]
    assets: list[AssetRow]


class GraphNode(BaseModel):
    id: str
    column: int  # 0 provider, 1 scope, 2 key, 3 model, 4 project
    label: str
    detail: str | None = None
    spend: str


class GraphEdge(BaseModel):
    source: str
    target: str
    spend: str


class GraphOut(BaseModel):
    evidence: str
    currency: str = "USD"
    start: date
    end: date
    total: str
    nodes: list[GraphNode]
    edges: list[GraphEdge]


def window(days: int, today: date) -> tuple[date, date]:
    return today - timedelta(days=days - 1), today


async def inventory(db: AsyncSession, org_id: uuid.UUID, start: date, end: date) -> InventoryOut:
    in_window = (UsageFact.org_id == org_id, UsageFact.day >= start, UsageFact.day <= end)
    usage: dict[tuple[str, str | None], list[int]] = {}
    for provider, model, i, o, cr, cw, req in await db.execute(
        select(
            UsageFact.provider,
            UsageFact.model,
            func.sum(UsageFact.input_tokens),
            func.sum(UsageFact.output_tokens),
            func.sum(UsageFact.cache_read_tokens),
            func.sum(UsageFact.cache_write_tokens),
            func.sum(UsageFact.requests),
        )
        .where(*in_window, UsageFact.kind == "usage", UsageFact.model.is_not(None))
        .group_by(UsageFact.provider, UsageFact.model)
    ):
        usage[(provider, model)] = [
            int(i or 0),
            int(o or 0),
            int(cr or 0) + int(cw or 0),
            int(req or 0),
        ]
    models: list[ModelRow] = []
    for provider, model, spend, first, last in await db.execute(
        select(
            UsageFact.provider,
            UsageFact.model,
            func.sum(UsageFact.cost_usd),
            func.min(UsageFact.day),
            func.max(UsageFact.day),
        )
        .where(*in_window, UsageFact.model.is_not(None))
        .group_by(UsageFact.provider, UsageFact.model)
        .order_by(func.sum(UsageFact.cost_usd).desc().nulls_last())
    ):
        counts = usage.get((provider, model), [0, 0, 0, 0])
        models.append(
            ModelRow(
                provider=PROVIDER_NAMES.get(provider, provider),
                model=model,
                spend=_usd(Decimal(spend or 0)),
                input_tokens=counts[0],
                output_tokens=counts[1],
                cache_tokens=counts[2],
                requests=counts[3],
                first_seen=first,
                last_seen=last,
            )
        )

    scope_spend: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    key_spend: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    project_of: dict[uuid.UUID, set[str]] = defaultdict(set)
    for scope, key, project, spend in await db.execute(
        select(
            UsageFact.scope_entity_id,
            UsageFact.api_key_entity_id,
            Project.name,
            func.sum(UsageFact.cost_usd),
        )
        .outerjoin(Project, Project.id == UsageFact.project_id)
        .where(*in_window, UsageFact.kind == "cost")
        .group_by(UsageFact.scope_entity_id, UsageFact.api_key_entity_id, Project.name)
    ):
        amount = Decimal(spend or 0)
        if scope:
            scope_spend[scope] += amount
            if project:
                project_of[scope].add(project)
        if key:
            key_spend[key] += amount
            if project:
                project_of[key].add(project)
    assets: list[AssetRow] = []
    for entity, provider, integration_name in await db.execute(
        select(ExternalEntity, Integration.provider, Integration.name)
        .join(Integration, Integration.id == ExternalEntity.integration_id)
        .where(ExternalEntity.org_id == org_id)
        .order_by(ExternalEntity.kind, func.lower(ExternalEntity.name))
    ):
        spend = key_spend.get(entity.id) if entity.kind == "api_key" else scope_spend.get(entity.id)
        projects = sorted(project_of.get(entity.id, set()))
        assets.append(
            AssetRow(
                id=entity.id,
                provider=PROVIDER_NAMES.get(provider, provider),
                integration=integration_name,
                kind=entity.kind,
                name=entity.name,
                external_id=entity.external_id,
                hint=entity.hint,
                status=entity.status,
                discovered=entity.discovered,
                spend=_usd(spend or ZERO),
                project=", ".join(projects) if projects else None,
            )
        )
    evidence = "measured" if models or assets else "none"
    return InventoryOut(evidence=evidence, start=start, end=end, models=models, assets=assets)


async def asset_graph(db: AsyncSession, org_id: uuid.UUID, start: date, end: date) -> GraphOut:
    scope_e = aliased(ExternalEntity)
    key_e = aliased(ExternalEntity)
    rows = await db.execute(
        select(
            Integration.id,
            Integration.provider,
            Integration.name,
            scope_e.id,
            scope_e.name,
            scope_e.kind,
            key_e.id,
            key_e.name,
            key_e.hint,
            UsageFact.model,
            UsageFact.line_item,
            Project.id,
            Project.name,
            func.sum(UsageFact.cost_usd),
        )
        .select_from(UsageFact)
        .join(Integration, Integration.id == UsageFact.integration_id)
        .outerjoin(scope_e, scope_e.id == UsageFact.scope_entity_id)
        .outerjoin(key_e, key_e.id == UsageFact.api_key_entity_id)
        .outerjoin(Project, Project.id == UsageFact.project_id)
        .where(
            UsageFact.org_id == org_id,
            UsageFact.kind == "cost",
            UsageFact.day >= start,
            UsageFact.day <= end,
        )
        .group_by(
            Integration.id,
            Integration.provider,
            Integration.name,
            scope_e.id,
            scope_e.name,
            scope_e.kind,
            key_e.id,
            key_e.name,
            key_e.hint,
            UsageFact.model,
            UsageFact.line_item,
            Project.id,
            Project.name,
        )
    )
    nodes: dict[str, GraphNode] = {}
    node_spend: dict[str, Decimal] = defaultdict(Decimal)
    edge_spend: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    total = ZERO

    def node(node_id: str, column: int, label: str, detail: str | None = None) -> str:
        if node_id not in nodes:
            nodes[node_id] = GraphNode(
                id=node_id, column=column, label=label, detail=detail, spend="0"
            )
        return node_id

    for (
        integration_id,
        provider,
        integration_name,
        scope_id,
        scope_name,
        scope_kind,
        key_id,
        key_name,
        key_hint,
        model,
        line_item,
        project_id,
        project_name,
        spend,
    ) in rows:
        amount = Decimal(spend or 0)
        if amount == 0:
            continue
        total += amount
        path = [
            node(
                f"i:{integration_id}", 0, PROVIDER_NAMES.get(provider, provider), integration_name
            ),
            node(
                f"s:{scope_id or integration_id}",
                1,
                scope_name or "No workspace or project",
                scope_kind,
            ),
            node(
                f"k:{key_id or f'none:{scope_id or integration_id}'}",
                2,
                key_name or "No API key",
                f"…{key_hint}" if key_hint else None,
            ),
            node(f"m:{provider}:{model or line_item}", 3, model or line_item or "Other charges"),
            node(f"p:{project_id or 'unattributed'}", 4, project_name or "Unattributed"),
        ]
        for node_id in path:
            node_spend[node_id] += amount
        for source, target in itertools.pairwise(path):
            edge_spend[(source, target)] += amount

    for node_id, amount in node_spend.items():
        nodes[node_id].spend = _usd(amount)
    return GraphOut(
        evidence="measured" if nodes else "none",
        start=start,
        end=end,
        total=_usd(total),
        nodes=sorted(nodes.values(), key=lambda n: (n.column, -node_spend[n.id])),
        edges=[
            GraphEdge(source=s, target=t, spend=_usd(a))
            for (s, t), a in sorted(edge_spend.items(), key=lambda kv: -kv[1])
        ],
    )
