"""
models/payout.py
----------------
Payout entity — records each individual payment made to a user.

Why this table exists:
  Provides an immutable ledger of every payment event. Separating payout
  records from the Sale ensures one sale can have at most one ADVANCE
  payout record and one FINAL payout record, queryable independently.
  Status tracks the payment lifecycle through the payment gateway.

Failure Recovery (Question 2):
  When a payout transitions to FAILED / CANCELLED / REJECTED the service
  layer credits its amount back to the user's withdrawable_balance.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    String,
    Float,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PayoutType(str, enum.Enum):
    """Whether this payout is an advance (10%) or final settlement."""

    ADVANCE = "advance"
    FINAL = "final"


class PayoutStatus(str, enum.Enum):
    """
    Payment gateway lifecycle.

    PENDING    → amount reserved, not yet sent
    PROCESSING → sent to payment processor
    SUCCESS    → confirmed received by user
    FAILED     → gateway returned failure   → triggers credit-back
    CANCELLED  → manually cancelled         → triggers credit-back
    REJECTED   → rejected by compliance     → triggers credit-back
    """

    PENDING = "pending"
    PROCESSING = "processing"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


# Statuses that require balance restoration
FAILED_PAYOUT_STATUSES = {
    PayoutStatus.FAILED,
    PayoutStatus.CANCELLED,
    PayoutStatus.REJECTED,
}


class Payout(db.Model):
    """
    Individual payout record.

    Attributes:
        id          : UUID primary key.
        user_id     : FK to User.
        sale_id     : FK to Sale (null for final bulk payouts).
        payout_type : ADVANCE or FINAL.
        amount      : Amount paid in INR.
        status      : PayoutStatus lifecycle.
        reference   : Optional external payment gateway reference.
        failure_reason : Human-readable failure description.
        processed_at: When the payout changed to terminal state.
        created_at  : Record creation timestamp.
        updated_at  : Last modification timestamp.
    """

    __tablename__ = "payouts"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    sale_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("sales.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    payout_type: Mapped[PayoutType] = mapped_column(
        SAEnum(PayoutType, name="payout_type", native_enum=False),
        nullable=False,
        index=True,
    )
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[PayoutStatus] = mapped_column(
        SAEnum(PayoutStatus, name="payout_status", native_enum=False),
        default=PayoutStatus.PENDING,
        nullable=False,
        index=True,
    )
    reference: Mapped[str | None] = mapped_column(String(200), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="payouts")
    sale: Mapped["Sale"] = relationship("Sale", back_populates="payouts")

    __table_args__ = (
        # Prevent duplicate advance payouts at DB level: one ADVANCE per sale
        Index("ix_payouts_sale_type", "sale_id", "payout_type", unique=True),
        Index("ix_payouts_user_status", "user_id", "status"),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<Payout id={self.id} type={self.payout_type} "
            f"amount={self.amount} status={self.status}>"
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "sale_id": self.sale_id,
            "payout_type": self.payout_type.value,
            "amount": round(self.amount, 2),
            "status": self.status.value,
            "reference": self.reference,
            "failure_reason": self.failure_reason,
            "processed_at": self.processed_at.isoformat() if self.processed_at else None,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
