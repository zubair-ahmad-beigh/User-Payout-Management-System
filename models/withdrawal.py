"""
models/withdrawal.py
--------------------
Withdrawal entity — represents a user's request to transfer their balance.

Why this table exists:
  Separates the act of "asking for money" from the payout records (which are
  system-initiated). Also enforces the 24-hour cooldown rule by storing the
  created_at timestamp and checking it at request time.

Failure Recovery:
  When status changes to FAILED / CANCELLED / REJECTED the service credits
  the withdrawn amount back to the user's withdrawable_balance.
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


class WithdrawalStatus(str, enum.Enum):
    """
    Withdrawal lifecycle:

    PENDING    → just created
    PROCESSING → sent to banking system
    SUCCESS    → money confirmed transferred
    FAILED     → bank rejected transfer    → triggers credit-back
    CANCELLED  → user or admin cancelled   → triggers credit-back
    REJECTED   → compliance rejection      → triggers credit-back
    """

    PENDING = "pending"
    PROCESSING = "processing"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


FAILED_WITHDRAWAL_STATUSES = {
    WithdrawalStatus.FAILED,
    WithdrawalStatus.CANCELLED,
    WithdrawalStatus.REJECTED,
}


class Withdrawal(db.Model):
    """
    User withdrawal request.

    Attributes:
        id              : UUID primary key.
        user_id         : FK to User.
        amount          : Amount requested for withdrawal.
        status          : WithdrawalStatus lifecycle.
        bank_reference  : Optional bank transaction reference.
        failure_reason  : Human-readable failure reason.
        processed_at    : Terminal state timestamp.
        balance_restored: True once credit-back has been applied (idempotent).
        created_at      : Request creation timestamp.
        updated_at      : Last modification.
    """

    __tablename__ = "withdrawals"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[WithdrawalStatus] = mapped_column(
        SAEnum(WithdrawalStatus, name="withdrawal_status", native_enum=False),
        default=WithdrawalStatus.PENDING,
        nullable=False,
        index=True,
    )
    bank_reference: Mapped[str | None] = mapped_column(String(200), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    balance_restored: Mapped[bool] = mapped_column(
        default=False, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="withdrawals")

    __table_args__ = (
        Index("ix_withdrawals_user_created", "user_id", "created_at"),
        Index("ix_withdrawals_user_status", "user_id", "status"),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<Withdrawal id={self.id} user={self.user_id} "
            f"amount={self.amount} status={self.status}>"
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "amount": round(self.amount, 2),
            "status": self.status.value,
            "bank_reference": self.bank_reference,
            "failure_reason": self.failure_reason,
            "processed_at": self.processed_at.isoformat() if self.processed_at else None,
            "balance_restored": self.balance_restored,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
