"""
repositories/sale_repository.py
--------------------------------
Data access layer for Sale entities.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session
from sqlalchemy import select, and_

from database import db
from models.sale import Sale, SaleStatus
from utils.exceptions import NotFoundError


class SaleRepository:
    """CRUD and query operations for Sale."""

    def __init__(self, session: Session | None = None) -> None:
        self._session = session or db.session

    # ── Queries ───────────────────────────────────────────────────────────────

    def get_by_id(self, sale_id: str) -> Sale:
        sale = self._session.get(Sale, sale_id)
        if not sale or sale.deleted_at is not None:
            raise NotFoundError(f"Sale '{sale_id}' not found.")
        return sale

    def get_by_id_for_update(self, sale_id: str) -> Sale:
        """Acquire write lock before status update."""
        stmt = (
            select(Sale)
            .where(and_(Sale.id == sale_id, Sale.deleted_at.is_(None)))
            .with_for_update()
        )
        sale = self._session.execute(stmt).scalar_one_or_none()
        if not sale:
            raise NotFoundError(f"Sale '{sale_id}' not found.")
        return sale

    def get_pending_unpaid_for_advance(self) -> list[Sale]:
        """
        Return all PENDING sales where advance has NOT been paid yet.

        This is the exact query the advance payout batch job uses.
        The composite index (user_id, status, advance_paid) covers this.
        """
        stmt = select(Sale).where(
            and_(
                Sale.status == SaleStatus.PENDING,
                Sale.advance_paid.is_(False),
                Sale.deleted_at.is_(None),
            )
        )
        return list(self._session.execute(stmt).scalars().all())

    def get_by_user(
        self,
        user_id: str,
        status: SaleStatus | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Sale], int]:
        """Paginated list of sales for a user, optionally filtered by status."""
        filters = [Sale.user_id == user_id, Sale.deleted_at.is_(None)]
        if status:
            filters.append(Sale.status == status)

        count_stmt = select(db.func.count()).select_from(Sale).where(and_(*filters))
        total = self._session.execute(count_stmt).scalar_one()

        stmt = (
            select(Sale)
            .where(and_(*filters))
            .order_by(Sale.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list(self._session.execute(stmt).scalars().all())
        return items, total

    def list_all(
        self,
        status: SaleStatus | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Sale], int]:
        """Paginated list of all sales (admin view)."""
        filters = [Sale.deleted_at.is_(None)]
        if status:
            filters.append(Sale.status == status)

        count_stmt = select(db.func.count()).select_from(Sale).where(and_(*filters))
        total = self._session.execute(count_stmt).scalar_one()

        stmt = (
            select(Sale)
            .where(and_(*filters))
            .order_by(Sale.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(self._session.execute(stmt).scalars().all()), total

    # ── Mutations ─────────────────────────────────────────────────────────────

    def create(
        self,
        user_id: str,
        brand_id: str,
        earning: float,
        reference_id: str | None = None,
        notes: str | None = None,
    ) -> Sale:
        sale = Sale(
            user_id=user_id,
            brand_id=brand_id,
            earning=earning,
            reference_id=reference_id,
            notes=notes,
        )
        self._session.add(sale)
        self._session.flush()
        return sale

    def mark_advance_paid(self, sale: Sale, advance_amount: float) -> Sale:
        """Set advance_paid=True and record the advance amount. Idempotent check is in service."""
        sale.advance_paid = True
        sale.advance_amount = advance_amount
        self._session.flush()
        return sale

    def update_status(
        self,
        sale: Sale,
        new_status: SaleStatus,
        notes: str | None = None,
    ) -> Sale:
        """Transition sale to new_status with timestamp."""
        sale.status = new_status
        sale.reconciled_at = datetime.now(timezone.utc)
        if notes:
            sale.notes = notes
        self._session.flush()
        return sale

    def soft_delete(self, sale_id: str) -> Sale:
        sale = self.get_by_id(sale_id)
        sale.deleted_at = datetime.now(timezone.utc)
        self._session.flush()
        return sale
