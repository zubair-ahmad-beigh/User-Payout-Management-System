"""
models/user.py
--------------
User entity — an affiliate user who earns through sales.

Why this table exists:
  Central entity. Owns balance, carry-forward adjustment, and all financial
  activity. Row-level locking (SELECT FOR UPDATE) is used on this table
  during all balance mutations to prevent concurrent double-spend.

Design notes:
  - `withdrawable_balance` is the current usable balance (INR paise stored
    as float for simplicity; production would use Decimal/integer paise).
  - `carry_forward_adjustment` holds the negative balance from rejected sales
    that must be deducted from future payouts.
  - `version_id` supports SQLAlchemy optimistic concurrency control as an
    additional safety net on top of row-level locks.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import String, Float, DateTime, Boolean, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(db.Model):
    """
    Affiliate user.

    Attributes:
        id                      : UUID primary key.
        name                    : Display name.
        email                   : Unique email address (login identifier).
        is_active               : Whether the user account is active.
        withdrawable_balance    : Current amount available for withdrawal (INR).
        carry_forward_adjustment: Accumulated negative adjustment from rejected
                                  sales. Always <= 0. Applied before next payout.
        last_withdrawal_at      : Timestamp of the most recent successful withdrawal.
                                  Used to enforce the 24-hour restriction.
        version_id              : Optimistic lock counter.
        created_at / updated_at : Audit timestamps.
    """

    __tablename__ = "users"
    __mapper_args__ = {"version_id_col": None}  # optimistic lock via version_id below

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Financial fields
    withdrawable_balance: Mapped[float] = mapped_column(
        Float, default=0.0, nullable=False
    )
    carry_forward_adjustment: Mapped[float] = mapped_column(
        Float, default=0.0, nullable=False
    )  # Always <= 0

    # 24-hour withdrawal gate
    last_withdrawal_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Optimistic concurrency control
    version_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    # Relationships
    sales: Mapped[list] = relationship(
        "Sale", back_populates="user", lazy="select"
    )
    payouts: Mapped[list] = relationship(
        "Payout", back_populates="user", lazy="select"
    )
    withdrawals: Mapped[list] = relationship(
        "Withdrawal", back_populates="user", lazy="select"
    )
    adjustment_ledger: Mapped[list] = relationship(
        "AdjustmentLedger", back_populates="user", lazy="select"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<User id={self.id} email={self.email!r} balance={self.withdrawable_balance}>"

    def to_dict(self) -> dict:
        """Serialise to plain dictionary for JSON responses."""
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "is_active": self.is_active,
            "withdrawable_balance": round(self.withdrawable_balance, 2),
            "carry_forward_adjustment": round(self.carry_forward_adjustment, 2),
            "last_withdrawal_at": (
                self.last_withdrawal_at.isoformat() if self.last_withdrawal_at else None
            ),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
