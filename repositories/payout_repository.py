"""
repositories/payout_repository.py
----------------------------------
Data access layer for Payout entities.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session
from sqlalchemy import select, and_

from database import db
from models.payout import Payout, PayoutType, PayoutStatus
from utils.exceptions import NotFoundError


class PayoutRepository:
    """CRUD and query operations for Payout."""

    def __init__(self, session: Session | None = None) -> None:
        self._session = session or db.session

    # ── Queries ───────────────────────────────────────────────────────────────

    def get_by_id(self, payout_id: str) -> Payout:
        payout = self._session.get(Payout, payout_id)
        if not payout:
            raise NotFoundError(f"Payout '{payout_id}' not found.")
        return payout

    def get_advance_payout_for_sale(self, sale_id: str) -> Payout | None:
        """
        Return the ADVANCE payout record for a sale, or None.
        Used for idempotency check: if one already exists, skip.
        """
        stmt = select(Payout).where(
            and_(
                Payout.sale_id == sale_id,
                Payout.payout_type == PayoutType.ADVANCE,
            )
        )
        return self._session.execute(stmt).scalar_one_or_none()

    def get_by_user(
        self,
        user_id: str,
        payout_type: PayoutType | None = None,
        status: PayoutStatus | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Payout], int]:
        """Paginated payouts for a user with optional filters."""
        filters = [Payout.user_id == user_id]
        if payout_type:
            filters.append(Payout.payout_type == payout_type)
        if status:
            filters.append(Payout.status == status)

        total = self._session.execute(
            select(db.func.count()).select_from(Payout).where(and_(*filters))
        ).scalar_one()
        items = self._session.execute(
            select(Payout)
            .where(and_(*filters))
            .order_by(Payout.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).scalars().all()
        return list(items), total

    def list_all(
        self,
        page: int = 1,
        page_size: int = 20,
        status: PayoutStatus | None = None,
    ) -> tuple[list[Payout], int]:
        filters = []
        if status:
            filters.append(Payout.status == status)
        where = and_(*filters) if filters else True
        total = self._session.execute(
            select(db.func.count()).select_from(Payout).where(where)
        ).scalar_one()
        items = self._session.execute(
            select(Payout)
            .where(where)
            .order_by(Payout.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).scalars().all()
        return list(items), total

    # ── Mutations ─────────────────────────────────────────────────────────────

    def create(
        self,
        user_id: str,
        amount: float,
        payout_type: PayoutType,
        sale_id: str | None = None,
        reference: str | None = None,
    ) -> Payout:
        payout = Payout(
            user_id=user_id,
            sale_id=sale_id,
            payout_type=payout_type,
            amount=amount,
            reference=reference,
        )
        self._session.add(payout)
        self._session.flush()
        return payout

    def update_status(
        self,
        payout: Payout,
        new_status: PayoutStatus,
        failure_reason: str | None = None,
        reference: str | None = None,
    ) -> Payout:
        payout.status = new_status
        payout.processed_at = datetime.now(timezone.utc)
        if failure_reason:
            payout.failure_reason = failure_reason
        if reference:
            payout.reference = reference
        self._session.flush()
        return payout
