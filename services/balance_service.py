"""
services/balance_service.py
-----------------------------
BalanceService — read-only balance calculation for a user.

Provides a holistic view of a user's financial state, combining:
  - Raw withdrawable_balance from the User record.
  - Pending carry-forward debit adjustments (from rejected sales).
  - Net withdrawable after adjustments.
  - Pending payout amounts not yet credited.
  - Ledger history.
"""

from __future__ import annotations

from sqlalchemy import select, and_

from database import db
from models.payout import Payout, PayoutStatus, PayoutType
from models.withdrawal import Withdrawal, WithdrawalStatus
from repositories.user_repository import UserRepository
from repositories.adjustment_ledger_repository import AdjustmentLedgerRepository
from repositories.audit_log_repository import AuditLogRepository
from utils.logger import get_logger

log = get_logger(__name__)


class BalanceService:
    """Read-only financial summary for a user."""

    def __init__(
        self,
        user_repo: UserRepository | None = None,
        adj_repo: AdjustmentLedgerRepository | None = None,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._user_repo = user_repo or UserRepository()
        self._adj_repo = adj_repo or AdjustmentLedgerRepository()
        self._audit_repo = audit_repo or AuditLogRepository()

    def get_balance(self, user_id: str) -> dict:
        """
        Return a detailed balance breakdown for a user.
        """
        user = self._user_repo.get_by_id(user_id)

        # Sum pending debit adjustments
        pending_debits = self._adj_repo.get_pending_debits_for_user(user_id)
        total_pending_debit = round(sum(d.amount for d in pending_debits), 2)

        # Net withdrawable = balance + carry_forward (carry_forward is <= 0)
        net_withdrawable = round(
            user.withdrawable_balance + user.carry_forward_adjustment, 2
        )

        # Pending payouts (advance/final not yet SUCCESS)
        pending_payouts_total = self._sum_pending_payouts(user_id)

        # Outstanding withdrawals
        open_withdrawals = self._sum_open_withdrawals(user_id)

        return {
            "user_id": user_id,
            "withdrawable_balance": round(user.withdrawable_balance, 2),
            "carry_forward_adjustment": round(user.carry_forward_adjustment, 2),
            "net_withdrawable": max(net_withdrawable, 0.0),
            "pending_debit_adjustments": total_pending_debit,
            "pending_payouts": pending_payouts_total,
            "open_withdrawals": open_withdrawals,
            "last_withdrawal_at": (
                user.last_withdrawal_at.isoformat() if user.last_withdrawal_at else None
            ),
        }

    def get_ledger(self, user_id: str, page: int = 1, page_size: int = 20) -> tuple[list, int]:
        """Return paginated adjustment ledger for a user."""
        self._user_repo.get_by_id(user_id)  # ensure user exists
        items, total = self._adj_repo.get_by_user(user_id, page=page, page_size=page_size)
        return [i.to_dict() for i in items], total

    # ── Private helpers ───────────────────────────────────────────────────────

    def _sum_pending_payouts(self, user_id: str) -> float:
        """Total amount of payouts not yet marked SUCCESS."""
        stmt = select(db.func.coalesce(db.func.sum(Payout.amount), 0.0)).where(
            and_(
                Payout.user_id == user_id,
                Payout.status.notin_([PayoutStatus.SUCCESS, PayoutStatus.FAILED,
                                       PayoutStatus.CANCELLED, PayoutStatus.REJECTED]),
            )
        )
        return round(float(db.session.execute(stmt).scalar_one()), 2)

    def _sum_open_withdrawals(self, user_id: str) -> float:
        """Total amount of withdrawals in PENDING/PROCESSING state."""
        stmt = select(db.func.coalesce(db.func.sum(Withdrawal.amount), 0.0)).where(
            and_(
                Withdrawal.user_id == user_id,
                Withdrawal.status.in_(
                    [WithdrawalStatus.PENDING, WithdrawalStatus.PROCESSING]
                ),
            )
        )
        return round(float(db.session.execute(stmt).scalar_one()), 2)
