"""
tests/test_advance_payout.py
------------------------------
Tests for AdvancePayoutService — covering idempotency, batch processing,
carry-forward adjustment consumption, and duplicate prevention.
"""

from __future__ import annotations

import pytest

from services.advance_payout_service import AdvancePayoutService
from models.sale import SaleStatus
from models.payout import PayoutType, PayoutStatus
from repositories.sale_repository import SaleRepository
from repositories.payout_repository import PayoutRepository
from repositories.user_repository import UserRepository
from database import db


class TestAdvancePayoutService:
    """Unit tests for advance payout batch logic."""

    def test_advance_payout_creates_10_percent(self, sample_sale, sample_user, db_session):
        """
        Given a pending sale of ₹100,
        When advance payout runs,
        Then a payout of ₹10 is created and user balance is ₹10.
        """
        svc = AdvancePayoutService(advance_percent=10.0)
        result = svc.run_batch()

        assert result["processed"] == 1
        assert result["skipped"] == 0

        # Verify sale is marked
        sale_repo = SaleRepository()
        sale = sale_repo.get_by_id(sample_sale.id)
        assert sale.advance_paid is True
        assert sale.advance_amount == 10.0

        # Verify user balance
        user_repo = UserRepository()
        user = user_repo.get_by_id(sample_user.id)
        assert user.withdrawable_balance == 10.0

        # Verify payout record
        payout_repo = PayoutRepository()
        payout = payout_repo.get_advance_payout_for_sale(sample_sale.id)
        assert payout is not None
        assert payout.amount == 10.0
        assert payout.payout_type == PayoutType.ADVANCE
        assert payout.status == PayoutStatus.SUCCESS

    def test_advance_payout_idempotent_flag(self, sample_sale, sample_user, db_session):
        """
        Running the batch twice must NOT create duplicate payouts.
        Guard 1: advance_paid flag check prevents the sale from appearing in
        the 'pending unpaid' query on the second run.
        Guard 2: unique DB index provides an additional safety net for race conditions.
        """
        svc = AdvancePayoutService(advance_percent=10.0)

        first = svc.run_batch()
        second = svc.run_batch()

        assert first["processed"] == 1
        # Second run: sale is marked advance_paid=True so the DB query returns 0 eligible
        # This means processed=0 AND skipped=0 (nothing was even considered)
        assert second["processed"] == 0
        assert second["failed"] == 0

        # Balance should still be 10.0, not 20.0
        user = UserRepository().get_by_id(sample_user.id)
        assert user.withdrawable_balance == 10.0

    def test_advance_payout_skips_non_pending(self, db_session, sample_user, sample_brand):
        """
        Approved or rejected sales must NOT receive advance payouts.
        """
        from models.sale import Sale
        approved_sale = Sale(
            user_id=sample_user.id,
            brand_id=sample_brand.id,
            earning=200.0,
            status=SaleStatus.APPROVED,
            reference_id="APPROVED-SALE",
        )
        db_session.add(approved_sale)
        db_session.flush()

        svc = AdvancePayoutService(advance_percent=10.0)
        result = svc.run_batch()

        assert result["processed"] == 0

    def test_advance_payout_30_inr_sale(self, sample_sale_30, sample_user, db_session):
        """
        Spec example: ₹30 sale → ₹3 advance payout.
        """
        svc = AdvancePayoutService(advance_percent=10.0)
        svc.run_batch()

        sale = SaleRepository().get_by_id(sample_sale_30.id)
        user = UserRepository().get_by_id(sample_user.id)

        assert sale.advance_amount == 3.0
        assert user.withdrawable_balance == 3.0

    def test_advance_payout_multiple_sales(self, db_session, sample_user, sample_brand):
        """
        Multiple pending sales for same user → all processed, balance correct.
        """
        from models.sale import Sale
        sales = [
            Sale(user_id=sample_user.id, brand_id=sample_brand.id, earning=100.0,
                 reference_id="M-001"),
            Sale(user_id=sample_user.id, brand_id=sample_brand.id, earning=200.0,
                 reference_id="M-002"),
            Sale(user_id=sample_user.id, brand_id=sample_brand.id, earning=50.0,
                 reference_id="M-003"),
        ]
        for s in sales:
            db_session.add(s)
        db_session.flush()

        svc = AdvancePayoutService(advance_percent=10.0)
        result = svc.run_batch()

        assert result["processed"] == 3
        user = UserRepository().get_by_id(sample_user.id)
        # 10 + 20 + 5 = 35
        assert user.withdrawable_balance == 35.0

    def test_advance_payout_consumes_carry_forward_debit(
        self, db_session, sample_user, sample_brand
    ):
        """
        If user has pending debit adjustments (from rejected sales),
        the advance payout should consume them first.
        """
        from models.sale import Sale
        from models.adjustment_ledger import AdjustmentLedger, AdjustmentType, AdjustmentStatus

        # Pre-existing debit of ₹5 on user
        adj = AdjustmentLedger(
            user_id=sample_user.id,
            amount=5.0,
            adj_type=AdjustmentType.DEBIT,
            status=AdjustmentStatus.PENDING,
            description="Pre-existing debit from rejected sale",
        )
        db_session.add(adj)

        # New sale that will yield ₹10 advance
        sale = Sale(
            user_id=sample_user.id,
            brand_id=sample_brand.id,
            earning=100.0,
            reference_id="DEBIT-TEST",
        )
        db_session.add(sale)
        db_session.flush()

        svc = AdvancePayoutService(advance_percent=10.0)
        svc.run_batch()

        user = UserRepository().get_by_id(sample_user.id)
        # ₹10 advance - ₹5 debit = ₹5 net credit
        assert user.withdrawable_balance == 5.0

        # Adjustment should be marked APPLIED
        db_session.refresh(adj)
        from models.adjustment_ledger import AdjustmentStatus
        assert adj.status == AdjustmentStatus.APPLIED
