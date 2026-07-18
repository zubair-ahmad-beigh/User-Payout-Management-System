"""
repositories/withdrawal_repository.py
---------------------------------------
Data access layer for Withdrawal entities.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session
from sqlalchemy import select, and_, desc

from database import db
from models.withdrawal import Withdrawal, WithdrawalStatus
from utils.exceptions import NotFoundError


class WithdrawalRepository:
    """CRUD and query operations for Withdrawal."""

    def __init__(self, session: Session | None = None) -> None:
        self._session = session or db.session

    # ── Queries ───────────────────────────────────────────────────────────────

    def get_by_id(self, withdrawal_id: str) -> Withdrawal:
        w = self._session.get(Withdrawal, withdrawal_id)
        if not w:
            raise NotFoundError(f"Withdrawal '{withdrawal_id}' not found.")
        return w

    def get_by_id_for_update(self, withdrawal_id: str) -> Withdrawal:
        stmt = (
            select(Withdrawal)
            .where(Withdrawal.id == withdrawal_id)
            .with_for_update()
        )
        w = self._session.execute(stmt).scalar_one_or_none()
        if not w:
            raise NotFoundError(f"Withdrawal '{withdrawal_id}' not found.")
        return w

    def get_last_successful_for_user(self, user_id: str) -> Withdrawal | None:
        """
        Return the most recent SUCCESS withdrawal for a user.
        Used to enforce the 24-hour cooldown.
        """
        stmt = (
            select(Withdrawal)
            .where(
                and_(
                    Withdrawal.user_id == user_id,
                    Withdrawal.status == WithdrawalStatus.SUCCESS,
                )
            )
            .order_by(desc(Withdrawal.created_at))
            .limit(1)
        )
        return self._session.execute(stmt).scalar_one_or_none()

    def get_pending_for_user(self, user_id: str) -> list[Withdrawal]:
        """Return open (PENDING / PROCESSING) withdrawals for a user."""
        stmt = select(Withdrawal).where(
            and_(
                Withdrawal.user_id == user_id,
                Withdrawal.status.in_(
                    [WithdrawalStatus.PENDING, WithdrawalStatus.PROCESSING]
                ),
            )
        )
        return list(self._session.execute(stmt).scalars().all())

    def get_by_user(
        self,
        user_id: str,
        status: WithdrawalStatus | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Withdrawal], int]:
        filters = [Withdrawal.user_id == user_id]
        if status:
            filters.append(Withdrawal.status == status)

        total = self._session.execute(
            select(db.func.count())
            .select_from(Withdrawal)
            .where(and_(*filters))
        ).scalar_one()
        items = self._session.execute(
            select(Withdrawal)
            .where(and_(*filters))
            .order_by(Withdrawal.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).scalars().all()
        return list(items), total

    def list_all(
        self,
        page: int = 1,
        page_size: int = 20,
        status: WithdrawalStatus | None = None,
    ) -> tuple[list[Withdrawal], int]:
        filters = []
        if status:
            filters.append(Withdrawal.status == status)
        where = and_(*filters) if filters else True
        total = self._session.execute(
            select(db.func.count()).select_from(Withdrawal).where(where)
        ).scalar_one()
        items = self._session.execute(
            select(Withdrawal)
            .where(where)
            .order_by(Withdrawal.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).scalars().all()
        return list(items), total

    # ── Mutations ─────────────────────────────────────────────────────────────

    def create(self, user_id: str, amount: float) -> Withdrawal:
        w = Withdrawal(user_id=user_id, amount=amount)
        self._session.add(w)
        self._session.flush()
        return w

    def update_status(
        self,
        withdrawal: Withdrawal,
        new_status: WithdrawalStatus,
        failure_reason: str | None = None,
        bank_reference: str | None = None,
    ) -> Withdrawal:
        withdrawal.status = new_status
        withdrawal.processed_at = datetime.now(timezone.utc)
        if failure_reason:
            withdrawal.failure_reason = failure_reason
        if bank_reference:
            withdrawal.bank_reference = bank_reference
        self._session.flush()
        return withdrawal

    def mark_balance_restored(self, withdrawal: Withdrawal) -> Withdrawal:
        """Idempotent flag: set once credit-back has been applied."""
        withdrawal.balance_restored = True
        self._session.flush()
        return withdrawal
