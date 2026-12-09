import uuid

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin


class DemoRequest(TimestampMixin, Base):
    """A "Book a demo" submission from the public homepage.

    Not tenant data: there is no organization yet. The API role may INSERT but not read these
    rows, so a bug in the API cannot leak them; the team reads them with the owner role."""

    __tablename__ = "demo_requests"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(320))
    company: Mapped[str] = mapped_column(String(160))
    role: Mapped[str] = mapped_column(String(120))
    monthly_ai_spend: Mapped[str] = mapped_column(String(32))
    ip: Mapped[str | None] = mapped_column(String(64))
