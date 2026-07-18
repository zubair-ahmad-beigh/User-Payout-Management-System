"""
models/sale.py
--------------
Sale entity — an individual affiliate sale event.

Why this table exists:
  Every sale is the source of truth for earnings. The advance_paid flag
  ensures idempotency: no sale ever receives two advance payouts regardless
  of how many times the batch job runs. Soft deletion (deleted_at) preserves
  audit history.

State Machine:
  PENDING → APPROVED  (via reconciliation)
  PENDING → REJECTED  (via reconciliation)
  (Terminal states: APPROVED, REJECTED — no further transitions allowed)
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    String,
    Float,
    DateTime,
    Boolean,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SaleStatus(str, enum.Enum):
    """Lifecycle states of a sale."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class Sale(db.Model):
    """
    Individual affiliate sale.

    Attributes:
        id            : UUID primary key.
        user_id       : FK to User — who earned this sale.
        brand_id      : FK to Brand — which merchant generated this sale.
        reference_id  : External reference from the merchant system (unique).
        earning       : Gross earning amount in INR.
        status        : SaleStatus enum.
        advance_paid  : True once the 10% advance payout has been issued.
                        Key idempotency guard.
        advance_amount: Actual advance amount paid (10% of earning).
        notes         : Optional admin notes.
        reconciled_at : Timestamp when admin changed status to approved/rejected.
        deleted_at    : Soft delete timestamp.
        created_at    : Sale creation timestamp.
        updated_at    : Last modification timestamp.
    """

    __tablename__ = "sales"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    brand_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("brands.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    reference_id: Mapped[str | None] = mapped_column(
        String(120), unique=True, nullable=True, index=True
    )
    earning: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[SaleStatus] = mapped_column(
        SAEnum(SaleStatus, name="sale_status", native_enum=False),
        default=SaleStatus.PENDING,
        nullable=False,
        index=True,
    )
    advance_paid: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, index=True
    )
    advance_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reconciled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="sales")
    brand: Mapped["Brand"] = relationship("Brand", back_populates="sales")
    payouts: Mapped[list] = relationship("Payout", back_populates="sale", lazy="select")

    # Composite index: find all pending, unpaid sales for a user efficiently
    __table_args__ = (
        Index("ix_sales_user_status_advance", "user_id", "status", "advance_paid"),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Sale id={self.id} user={self.user_id} earning={self.earning} status={self.status}>"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "brand_id": self.brand_id,
            "reference_id": self.reference_id,
            "earning": round(self.earning, 2),
            "status": self.status.value,
            "advance_paid": self.advance_paid,
            "advance_amount": round(self.advance_amount, 2),
            "notes": self.notes,
            "reconciled_at": self.reconciled_at.isoformat() if self.reconciled_at else None,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
