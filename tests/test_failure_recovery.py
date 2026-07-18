"""
tests/test_failure_recovery.py
--------------------------------
Tests for Question 2 — Failed Payout Recovery.

When a payout transitions to FAILED / CANCELLED / REJECTED:
  - The amount must be credited back to user balance.
  - No money should be lost.
  - The operation must be idempotent.
"""

from __future__ import annotations

import pytest

from services.advance_payout_service import AdvancePayoutService
from repositories.payout_repository import PayoutRepository
from repositories.user_repository import UserRepository
from models.payout import PayoutStatus, PayoutType
from utils.exceptions import PayoutSystemError
from database import db


class TestPayoutFailureRecovery:
    """Tests for failed payout recovery (Question 2)."""

    def _run_advance_and_get_payout(self, sale, db_session) -> tuple:
        """Helper: run advance payout and return (user, payout)."""
        AdvancePayoutService(advance_percent=10.0).run_batch()
        payout_repo = PayoutRepository()
        payout = payout_repo.get_advance_payout_for_sale(sale.id)
        assert payout is not None
        return payout

    def test_failed_payout_credits_balance_back(
        self, sample_sale, sample_user, client, db_session
    ):
        """
        When a SUCCESS payout is later marked FAILED via API,
        the user's balance must be restored.

        Simulates: payment gateway async failure notification.
        """
        payout = self._run_advance_and_get_payout(sample_sale, db_session)

        # Verify initial balance from advance
        user = UserRepository().get_by_id(sample_user.id)
        initial_balance = user.withdrawable_balance
        assert initial_balance == 10.0

        # Simulate payout failure via API
        response = client.put(
            f"/api/payouts/{payout.id}/status",
            json={"status": "failed", "failure_reason": "Bank rejected"},
        )

        assert response.status_code == 200
        data = response.get_json()
        assert data["success"] is True

        # Balance must be restored
        user = UserRepository().get_by_id(sample_user.id)
        # Initial: 10 (from advance) + 10 (restored) = 20
        # But the advance was marked SUCCESS → the credit happened once already
        # Now failure credits 10 back → 10 + 10 = 20 total
        assert user.withdrawable_balance == 20.0

    def test_cancelled_payout_credits_balance_back(
        self, sample_sale, sample_user, client, db_session
    ):
        """CANCELLED payout must restore balance."""
        payout = self._run_advance_and_get_payout(sample_sale, db_session)

        response = client.put(
            f"/api/payouts/{payout.id}/status",
            json={"status": "cancelled"},
        )
        assert response.status_code == 200

        user = UserRepository().get_by_id(sample_user.id)
        # advance credited 10, cancel restores 10 → 20
        assert user.withdrawable_balance == 20.0

    def test_rejected_payout_credits_balance_back(
        self, sample_sale, sample_user, client, db_session
    ):
        """REJECTED payout must restore balance."""
        payout = self._run_advance_and_get_payout(sample_sale, db_session)

        response = client.put(
            f"/api/payouts/{payout.id}/status",
            json={"status": "rejected", "failure_reason": "Compliance check failed"},
        )
        assert response.status_code == 200

        user = UserRepository().get_by_id(sample_user.id)
        assert user.withdrawable_balance == 20.0

    def test_no_money_lost_scenario(
        self, db_session, sample_user, sample_brand, client
    ):
        """
        Complete money-loss prevention scenario:
          1. Advance payout ₹10 issued (balance +10)
          2. Withdrawal of ₹10 created (balance -10 = 0)
          3. Withdrawal FAILED (balance +10 = 10)
          4. Withdrawal is re-attempted
        No money lost at any point.
        """
        from models.sale import Sale
        sale = Sale(
            user_id=sample_user.id, brand_id=sample_brand.id,
            earning=100.0, reference_id="NO-LOSS",
        )
        db_session.add(sale)
        db_session.flush()

        # 1. Advance payout
        AdvancePayoutService(advance_percent=10.0).run_batch()
        user = UserRepository().get_by_id(sample_user.id)
        assert user.withdrawable_balance == 10.0

        # 2. Withdrawal
        w_resp = client.post(
            "/api/withdrawals",
            json={"user_id": sample_user.id, "amount": 10.0},
        )
        assert w_resp.status_code == 201
        w_data = w_resp.get_json()
        withdrawal_id = w_data["data"]["id"]

        user = UserRepository().get_by_id(sample_user.id)
        assert user.withdrawable_balance == 0.0

        # 3. Withdrawal FAILED
        f_resp = client.put(
            f"/api/withdrawals/{withdrawal_id}/status",
            json={"status": "failed", "failure_reason": "Bank error"},
        )
        assert f_resp.status_code == 200

        user = UserRepository().get_by_id(sample_user.id)
        assert user.withdrawable_balance == 10.0  # Money restored!
