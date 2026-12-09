"""ROI assumptions: the customer's own inputs to the estimated-value calculation.

Versioned: every change adds a row with the next version number; rows are never updated, so
any past estimate can be reproduced from the version it used.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class RoiAssumptions(Base):
    __tablename__ = "roi_assumptions"
    __table_args__ = (
        UniqueConstraint("org_id", "version", name="uq_roi_assumptions_version"),
        ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        CheckConstraint(
            "minutes_saved_per_active_day >= 0 AND minutes_saved_per_active_day <= 480",
            name="minutes_range",
        ),
        CheckConstraint(
            "loaded_hourly_cost_usd > 0 AND loaded_hourly_cost_usd <= 10000", name="rate_range"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    version: Mapped[int] = mapped_column(Integer)
    minutes_saved_per_active_day: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    loaded_hourly_cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    note: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
