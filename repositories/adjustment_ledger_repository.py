"""
repositories/adjustment_ledger_repository.py
---------------------------------------------
Data access layer for AdjustmentLedger entities.
"""

from __future__ import annotations

from sqlalchemy.orm import Session
from sqlalchemy import select, and_

from database import db
from models.adjustment_ledger import AdjustmentLedger, AdjustmentType, AdjustmentStatus
from utils.exceptions import NotFoundError


class AdjustmentLedgerRepository:
    """CRUD and query operations for AdjustmentLedger."""

    def __init__(self, session: Session | None = None) -> None:
        self._session = session or db.session

    # ── Queries ───────────────────────────────────────────────────────────────

    def get_by_id(self, adj_id: str) -> AdjustmentLedger:
        adj = self._session.get(AdjustmentLedger, adj_id)
        if not adj:
            raise NotFoundError(f"Adjustment '{adj_id}' not found.")
        return adj

    def get_pending_debits_for_user(self, user_id: str) -> list[AdjustmentLedger]:
        """
        Return all unresolved DEBIT adjustments for a user.
        These are consumed before crediting a final payout.
        """
        stmt = select(AdjustmentLedger).where(
            and_(
                AdjustmentLedger.user_id == user_id,
                AdjustmentLedger.adj_type == AdjustmentType.DEBIT,
                AdjustmentLedger.status == AdjustmentStatus.PENDING,
            )
        ).order_by(AdjustmentLedger.created_at.asc())
        return list(self._session.execute(stmt).scalars().all())

    def get_by_user(
        self,
        user_id: str,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[AdjustmentLedger], int]:
        filters = [AdjustmentLedger.user_id == user_id]
        total = self._session.execute(
            select(db.func.count())
            .select_from(AdjustmentLedger)
            .where(and_(*filters))
        ).scalar_one()
        items = self._session.execute(
            select(AdjustmentLedger)
            .where(and_(*filters))
            .order_by(AdjustmentLedger.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).scalars().all()
        return list(items), total

    def get_pending_debit_for_sale(self, sale_id: str) -> AdjustmentLedger | None:
        """Check if a rejected sale already has a pending debit adjustment (idempotency)."""
        stmt = select(AdjustmentLedger).where(
            and_(
                AdjustmentLedger.sale_id == sale_id,
                AdjustmentLedger.adj_type == AdjustmentType.DEBIT,
                AdjustmentLedger.status == AdjustmentStatus.PENDING,
            )
        )
        return self._session.execute(stmt).scalar_one_or_none()

    # ── Mutations ─────────────────────────────────────────────────────────────

    def create_debit(
        self,
        user_id: str,
        amount: float,
        sale_id: str | None = None,
        description: str | None = None,
    ) -> AdjustmentLedger:
        """Create a pending negative adjustment for a rejected sale."""
        adj = AdjustmentLedger(
            user_id=user_id,
            amount=amount,
            adj_type=AdjustmentType.DEBIT,
            sale_id=sale_id,
            description=description,
        )
        self._session.add(adj)
        self._session.flush()
        return adj

    def create_credit(
        self,
        user_id: str,
        amount: float,
        sale_id: str | None = None,
        description: str | None = None,
    ) -> AdjustmentLedger:
        """Create a positive adjustment (manual correction)."""
        adj = AdjustmentLedger(
            user_id=user_id,
            amount=amount,
            adj_type=AdjustmentType.CREDIT,
            sale_id=sale_id,
            description=description,
        )
        self._session.add(adj)
        self._session.flush()
        return adj

    def mark_applied(
        self, adj: AdjustmentLedger, payout_id: str | None = None
    ) -> AdjustmentLedger:
        """Mark adjustment as consumed by a payout."""
        adj.status = AdjustmentStatus.APPLIED
        if payout_id:
            adj.payout_id = payout_id
        self._session.flush()
        return adj
