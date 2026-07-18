"""
models/adjustment_ledger.py
---------------------------
AdjustmentLedger — tracks negative carry-forward adjustments from rejected sales.

Why this table exists:
  When a sale is rejected, the user owes back their advance payout. Rather
  than allowing a negative balance (which breaks withdrawal logic), we store
  the debit as a PENDING ledger entry. The next time a payout is calculated
  for this user, pending debits are consumed first.

  This table also records positive credits (e.g. manual corrections) for a
  complete double-entry style ledger.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import String, Float, DateTime, Enum as SAEnum, ForeignKey, Text, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AdjustmentType(str, enum.Enum):
    """Direction of adjustment."""

    DEBIT = "debit"    # Negative — money owed back
    CREDIT = "credit"  # Positive — correction or reversal


class AdjustmentStatus(str, enum.Enum):
    """Whether the adjustment has been applied to a future payout."""

    PENDING = "pending"      # Not yet consumed
    APPLIED = "applied"      # Deducted from a subsequent payout
    REVERSED = "reversed"    # Manually reversed by admin


class AdjustmentLedger(db.Model):
    """
    Double-entry adjustment record.

    Attributes:
        id          : UUID primary key.
        user_id     : FK to User.
        sale_id     : FK to Sale that triggered this adjustment (if applicable).
        payout_id   : FK to Payout that consumed this adjustment (if applied).
        amount      : Absolute amount (always positive; direction from adj_type).
        adj_type    : DEBIT or CREDIT.
        status      : PENDING → APPLIED when consumed.
        description : Human-readable reason.
        created_at  : Timestamp.
        updated_at  : Last modification.
    """

    __tablename__ = "adjustment_ledger"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    sale_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("sales.id", ondelete="RESTRICT"), nullable=True
    )
    payout_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("payouts.id", ondelete="SET NULL"), nullable=True
    )
    amount: Mapped[float] = mapped_column(Float, nullable=False)  # Always positive
    adj_type: Mapped[AdjustmentType] = mapped_column(
        SAEnum(AdjustmentType, name="adjustment_type", native_enum=False),
        nullable=False,
    )
    status: Mapped[AdjustmentStatus] = mapped_column(
        SAEnum(AdjustmentStatus, name="adjustment_status", native_enum=False),
        default=AdjustmentStatus.PENDING,
        nullable=False,
        index=True,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="adjustment_ledger")

    __table_args__ = (
        Index("ix_adj_user_status", "user_id", "status"),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<AdjustmentLedger id={self.id} user={self.user_id} "
            f"type={self.adj_type} amount={self.amount} status={self.status}>"
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "sale_id": self.sale_id,
            "payout_id": self.payout_id,
            "amount": round(self.amount, 2),
            "adj_type": self.adj_type.value,
            "status": self.status.value,
            "description": self.description,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
