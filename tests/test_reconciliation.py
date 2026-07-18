"""
tests/test_reconciliation.py
------------------------------
Tests for ReconciliationService — approved/rejected transitions,
carry-forward logic, and double-reconciliation prevention.
"""

from __future__ import annotations

import pytest

from services.advance_payout_service import AdvancePayoutService
from services.reconciliation_service import ReconciliationService
from models.sale import SaleStatus
from repositories.sale_repository import SaleRepository
from repositories.user_repository import UserRepository
from repositories.adjustment_ledger_repository import AdjustmentLedgerRepository
from utils.exceptions import AlreadyReconciledError, InvalidStatusTransitionError
from database import db


class TestReconciliationService:
    """Tests for sale reconciliation (approval and rejection)."""

    def test_approved_sale_credits_net_payout(
        self, sample_sale_30, sample_user, db_session
    ):
        """
        Spec example:
          Sale = ₹30, Advance Paid = ₹3, Status → Approved
          Final payout = ₹27
        """
        # Run advance first
        AdvancePayoutService(advance_percent=10.0).run_batch()

        user_before = UserRepository().get_by_id(sample_user.id)
        assert user_before.withdrawable_balance == 3.0

        svc = ReconciliationService()
        result = svc.reconcile(sale_id=sample_sale_30.id, new_status="approved")

        assert result["action"] == "approved"
        assert result["net_payout"] == 27.0

        user_after = UserRepository().get_by_id(sample_user.id)
        # 3 (advance) + 27 (final) = 30
        assert user_after.withdrawable_balance == 30.0

    def test_rejected_sale_creates_negative_adjustment(
        self, sample_sale_50, sample_user, db_session
    ):
        """
        Spec example:
          Sale = ₹50, Advance Paid = ₹5, Status → Rejected
          Adjustment = -₹5 (deducted from future payouts)
        """
        AdvancePayoutService(advance_percent=10.0).run_batch()

        svc = ReconciliationService()
        result = svc.reconcile(sale_id=sample_sale_50.id, new_status="rejected")

        assert result["action"] == "rejected"
        assert result["advance_recovered"] == 5.0
        assert result["adjustment_id"] is not None

        # User carry_forward should reflect -5
        user = UserRepository().get_by_id(sample_user.id)
        assert user.carry_forward_adjustment == -5.0

        # A pending debit adjustment must exist
        adj_repo = AdjustmentLedgerRepository()
        pending = adj_repo.get_pending_debits_for_user(sample_user.id)
        assert len(pending) == 1
        assert pending[0].amount == 5.0

    def test_double_reconciliation_blocked(self, sample_sale, sample_user, db_session):
        """
        Reconciling the same sale twice must raise AlreadyReconciledError.
        """
        svc = ReconciliationService()
        svc.reconcile(sale_id=sample_sale.id, new_status="approved")

        with pytest.raises(AlreadyReconciledError):
            svc.reconcile(sale_id=sample_sale.id, new_status="rejected")

    def test_invalid_status_raises_error(self, sample_sale, db_session):
        """
        Passing an invalid status string must raise InvalidStatusTransitionError.
        """
        svc = ReconciliationService()
        with pytest.raises(InvalidStatusTransitionError):
            svc.reconcile(sale_id=sample_sale.id, new_status="pending")

    def test_rejected_debit_consumed_by_next_payout(
        self, db_session, sample_user, sample_brand
    ):
        """
        Scenario:
          1. Sale A (₹50) → advance ₹5 → rejected → debit ₹5
          2. Sale B (₹100) → advance ₹10 → net credit = ₹10 - ₹5 = ₹5
        """
        from models.sale import Sale

        sale_a = Sale(
            user_id=sample_user.id, brand_id=sample_brand.id,
            earning=50.0, reference_id="CONSUMP-A"
        )
        sale_b = Sale(
            user_id=sample_user.id, brand_id=sample_brand.id,
            earning=100.0, reference_id="CONSUMP-B"
        )
        db_session.add_all([sale_a, sale_b])
        db_session.flush()

        # Step 1: Advance only sale_a first
        svc_advance = AdvancePayoutService(advance_percent=10.0)
        # Manual: only process sale_a
        svc_advance.process_single(sale_a.id)

        # Step 2: Reject sale_a
        ReconciliationService().reconcile(sale_id=sale_a.id, new_status="rejected")

        # After rejection: balance=0 (advance was 5, carry=-5), net=0
        user = UserRepository().get_by_id(sample_user.id)
        assert user.withdrawable_balance == 5.0  # advance credited; carry tracks debt

        # Step 3: Advance sale_b → should consume the -5 adjustment
        svc_advance.process_single(sale_b.id)

        user = UserRepository().get_by_id(sample_user.id)
        # sale_b advance = 10, debit consumed = 5 → net credit = 5
        # total balance = 5 (from sale_a advance, not yet deducted from balance) + 5 = 10
        # Actually: advance_a = 5 credited, reject deducts via carry not balance.
        # sale_b advance = 10 - 5 (consumed adj) = 5 net
        # Expected withdrawable: 5 + 5 = 10
        assert user.withdrawable_balance == 10.0

    def test_sale_without_advance_approval(self, db_session, sample_user, sample_brand):
        """
        A sale approved without prior advance payout should credit 100% of earning.
        """
        from models.sale import Sale

        sale = Sale(
            user_id=sample_user.id, brand_id=sample_brand.id,
            earning=50.0, reference_id="NO-ADV"
        )
        db_session.add(sale)
        db_session.flush()

        ReconciliationService().reconcile(sale_id=sale.id, new_status="approved")

        user = UserRepository().get_by_id(sample_user.id)
        # advance_amount=0, net=50
        assert user.withdrawable_balance == 50.0
