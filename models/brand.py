"""
models/brand.py
---------------
Brand entity — represents an affiliate merchant brand.

Why this table exists:
  Sales are always associated with a brand. This allows future features like
  per-brand commission rates, brand-level reporting, and multi-tenancy.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import String, DateTime, Boolean, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Brand(db.Model):
    """
    Affiliate merchant brand.

    Attributes:
        id          : UUID primary key.
        name        : Human-readable brand name (unique).
        description : Optional brand description.
        is_active   : Soft-disable a brand without deleting it.
        created_at  : Record creation timestamp.
        updated_at  : Last modification timestamp.
        sales       : Back-reference to all Sales for this brand.
    """

    __tablename__ = "brands"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    # Relationships
    sales: Mapped[list] = relationship("Sale", back_populates="brand", lazy="select")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Brand id={self.id} name={self.name!r}>"

    def to_dict(self) -> dict:
        """Serialise to plain dictionary for JSON responses."""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
