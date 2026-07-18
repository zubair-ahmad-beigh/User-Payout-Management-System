"""
tests/test_withdrawal.py
--------------------------
Tests for WithdrawalService — covering 24h cooldown, balance checks,
state machine transitions, and idempotent balance restoration.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.withdrawal_service import WithdrawalService
from models.withdrawal import WithdrawalStatus
from repositories.user_repository import UserRepository
from repositories.withdrawal_repository import WithdrawalRepository
from utils.exceptions import (
    WithdrawalCooldownError,
    InsufficientBalanceError,
    InvalidStatusTransitionError,
)
from database import db


class TestWithdrawalService:
    """Tests for the withdrawal lifecycle."""

    def test_successful_withdrawal(self, sample_user_with_balance, db_session):
        """
        User with ₹500 balance can withdraw ₹100.
        Balance should decrease to ₹400.
        Withdrawal record should be PENDING.
        """
        svc = WithdrawalService()
        result = svc.create_withdrawal(
            user_id=sample_user_with_balance.id, amount=100.0
        )

        assert result["status"] == WithdrawalStatus.PENDING.value
        assert result["amount"] == 100.0

        user = UserRepository().get_by_id(sample_user_with_balance.id)
        assert user.withdrawable_balance == 400.0

    def test_insufficient_balance_raises_error(self, sample_user, db_session):
        """
        User with ₹0 balance cannot withdraw ₹50.
        Must raise InsufficientBalanceError.
        """
        svc = WithdrawalService()
        with pytest.raises(InsufficientBalanceError) as exc_info:
            svc.create_withdrawal(user_id=sample_user.id, amount=50.0)
        assert "Insufficient balance" in str(exc_info.value)

    def test_24h_cooldown_enforced(self, sample_user_with_balance, db_session):
        """
        A second withdrawal within 24 hours must raise WithdrawalCooldownError.
        """
        svc = WithdrawalService(cooldown_hours=24)

        # First withdrawal succeeds directly (PENDING→SUCCESS is now valid)
        w = svc.create_withdrawal(user_id=sample_user_with_balance.id, amount=50.0)
        svc.update_withdrawal_status(w["id"], "success")

        # Second withdrawal attempt within 24h
        with pytest.raises(WithdrawalCooldownError) as exc_info:
            svc.create_withdrawal(user_id=sample_user_with_balance.id, amount=50.0)
        assert "cooldown" in str(exc_info.value.message).lower() or \
               "wait" in str(exc_info.value.message).lower()

    def test_withdrawal_after_cooldown_passes(self, sample_user_with_balance, db_session):
        """
        A withdrawal more than 24 hours after the last success should be allowed.
        We simulate this by manually setting last_withdrawal_at to 25h ago.
        """
        from datetime import timezone
        user_repo = UserRepository()
        user = user_repo.get_by_id(sample_user_with_balance.id)
        user.last_withdrawal_at = datetime.now(timezone.utc) - timedelta(hours=25)
        db_session.flush()

        svc = WithdrawalService(cooldown_hours=24)
        result = svc.create_withdrawal(
            user_id=sample_user_with_balance.id, amount=50.0
        )
        assert result["status"] == WithdrawalStatus.PENDING.value

    def test_failed_withdrawal_restores_balance(self, sample_user_with_balance, db_session):
        """
        When a withdrawal transitions to FAILED, the amount must be credited back.
        """
        svc = WithdrawalService()
        withdrawal = svc.create_withdrawal(
            user_id=sample_user_with_balance.id, amount=100.0
        )

        user_after_create = UserRepository().get_by_id(sample_user_with_balance.id)
        assert user_after_create.withdrawable_balance == 400.0

        # Mark as failed → balance must be restored
        svc.update_withdrawal_status(
            withdrawal_id=withdrawal["id"],
            new_status="failed",
            failure_reason="Bank transfer failed",
        )

        user_after_fail = UserRepository().get_by_id(sample_user_with_balance.id)
        assert user_after_fail.withdrawable_balance == 500.0

    def test_cancelled_withdrawal_restores_balance(self, sample_user_with_balance, db_session):
        """When cancelled, balance is restored."""
        svc = WithdrawalService()
        withdrawal = svc.create_withdrawal(
            user_id=sample_user_with_balance.id, amount=200.0
        )

        svc.update_withdrawal_status(withdrawal["id"], "cancelled")

        user = UserRepository().get_by_id(sample_user_with_balance.id)
        assert user.withdrawable_balance == 500.0

    def test_rejected_withdrawal_restores_balance(self, sample_user_with_balance, db_session):
        """When rejected by compliance, balance is restored."""
        svc = WithdrawalService()
        withdrawal = svc.create_withdrawal(
            user_id=sample_user_with_balance.id, amount=300.0
        )

        svc.update_withdrawal_status(withdrawal["id"], "rejected")

        user = UserRepository().get_by_id(sample_user_with_balance.id)
        assert user.withdrawable_balance == 500.0

    def test_balance_restoration_idempotent(self, sample_user_with_balance, db_session):
        """
        Calling update_withdrawal_status with FAILED twice must NOT restore balance twice.
        balance_restored flag must prevent double credit.
        """
        svc = WithdrawalService()
        withdrawal = svc.create_withdrawal(
            user_id=sample_user_with_balance.id, amount=100.0
        )
        withdrawal_id = withdrawal["id"]

        # First failure
        svc.update_withdrawal_status(withdrawal_id, "failed")
        user = UserRepository().get_by_id(sample_user_with_balance.id)
        assert user.withdrawable_balance == 500.0

        # The withdrawal is now in terminal state — second call must raise
        with pytest.raises(InvalidStatusTransitionError):
            svc.update_withdrawal_status(withdrawal_id, "failed")

        # Balance must still be 500.0 (not 600.0)
        user = UserRepository().get_by_id(sample_user_with_balance.id)
        assert user.withdrawable_balance == 500.0

    def test_success_stamps_last_withdrawal_at(self, sample_user_with_balance, db_session):
        """SUCCESS transition must update user.last_withdrawal_at."""
        svc = WithdrawalService()
        withdrawal = svc.create_withdrawal(
            user_id=sample_user_with_balance.id, amount=50.0
        )
        # Direct PENDING → SUCCESS (valid with updated state machine)
        svc.update_withdrawal_status(withdrawal["id"], "success")

        user = UserRepository().get_by_id(sample_user_with_balance.id)
        assert user.last_withdrawal_at is not None

    def test_invalid_status_transition_raises_error(
        self, sample_user_with_balance, db_session
    ):
        """
        SUCCESS → FAILED is not a valid transition and must raise.
        """
        svc = WithdrawalService()
        w = svc.create_withdrawal(user_id=sample_user_with_balance.id, amount=50.0)
        # Go PENDING → SUCCESS (direct, now valid)
        svc.update_withdrawal_status(w["id"], "success")

        with pytest.raises(InvalidStatusTransitionError):
            svc.update_withdrawal_status(w["id"], "failed")
