"""
services/withdrawal_service.py
--------------------------------
WithdrawalService — manages the full withdrawal lifecycle.

Business rules enforced:
  1. User must have sufficient withdrawable_balance.
  2. Last SUCCESSFUL withdrawal must be >= 24 hours ago.
  3. Balance is debited atomically when withdrawal is created.
  4. On FAILED / CANCELLED / REJECTED: credit balance back (idempotent).
  5. On SUCCESS: stamp last_withdrawal_at on the user for next cooldown check.

Concurrency:
  get_by_id_for_update() acquires a write lock on the user row before any
  balance mutation. This prevents two simultaneous withdrawal requests from
  both seeing a sufficient balance and both succeeding.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from database import db
from models.withdrawal import WithdrawalStatus, FAILED_WITHDRAWAL_STATUSES
from repositories.user_repository import UserRepository
from repositories.withdrawal_repository import WithdrawalRepository
from services.audit_service import AuditService
from utils.exceptions import (
    InsufficientBalanceError,
    WithdrawalCooldownError,
    InvalidStatusTransitionError,
    ConflictError,
)
from utils.logger import get_logger

log = get_logger(__name__)

# Valid transitions for withdrawal status machine
_VALID_TRANSITIONS: dict[WithdrawalStatus, set[WithdrawalStatus]] = {
    WithdrawalStatus.PENDING: {
        WithdrawalStatus.PROCESSING,
        WithdrawalStatus.SUCCESS,      # Allow direct success (e.g. instant transfers)
        WithdrawalStatus.FAILED,       # Allow direct failure (bank immediately rejects)
        WithdrawalStatus.CANCELLED,
        WithdrawalStatus.REJECTED,
    },
    WithdrawalStatus.PROCESSING: {
        WithdrawalStatus.SUCCESS,
        WithdrawalStatus.FAILED,
        WithdrawalStatus.CANCELLED,
    },
    WithdrawalStatus.SUCCESS: set(),      # Terminal
    WithdrawalStatus.FAILED: set(),       # Terminal
    WithdrawalStatus.CANCELLED: set(),    # Terminal
    WithdrawalStatus.REJECTED: set(),     # Terminal
}


class WithdrawalService:
    """Manages withdrawal creation and lifecycle transitions."""

    def __init__(
        self,
        user_repo: UserRepository | None = None,
        withdrawal_repo: WithdrawalRepository | None = None,
        audit_service: AuditService | None = None,
        cooldown_hours: int = 24,
    ) -> None:
        self._user_repo = user_repo or UserRepository()
        self._withdrawal_repo = withdrawal_repo or WithdrawalRepository()
        self._audit = audit_service or AuditService()
        self._cooldown_hours = cooldown_hours

    def create_withdrawal(self, user_id: str, amount: float) -> dict:
        """
        Request a new withdrawal.

        Steps:
          1. Lock user row.
          2. Check 24h cooldown.
          3. Check sufficient balance.
          4. Debit balance.
          5. Create withdrawal record.
          6. Audit.
        """
        if amount <= 0:
            raise InvalidStatusTransitionError("Withdrawal amount must be positive.")

        # 1. Lock user
        user = self._user_repo.get_by_id_for_update(user_id)

        # 2. 24h cooldown check
        self._check_cooldown(user)

        # 3. Balance check
        if user.withdrawable_balance < amount:
            raise InsufficientBalanceError(
                f"Insufficient balance. Available: ₹{user.withdrawable_balance:.2f}, "
                f"Requested: ₹{amount:.2f}",
                details={
                    "available": user.withdrawable_balance,
                    "requested": amount,
                },
            )

        # 4. Debit balance
        self._user_repo.debit_balance(user_id, amount)

        # 5. Create withdrawal
        withdrawal = self._withdrawal_repo.create(user_id=user_id, amount=amount)

        # 6. Audit
        self._audit.log_withdrawal_created(withdrawal.id, user_id, amount)

        db.session.commit()
        log.info(
            "withdrawal.created",
            withdrawal_id=withdrawal.id,
            user_id=user_id,
            amount=amount,
        )
        return withdrawal.to_dict()

    def update_withdrawal_status(
        self,
        withdrawal_id: str,
        new_status: str,
        failure_reason: str | None = None,
        bank_reference: str | None = None,
        actor_id: str | None = None,
    ) -> dict:
        """
        Transition a withdrawal to a new status.

        Handles balance restoration for terminal failure states.
        Handles last_withdrawal_at stamping for SUCCESS.
        """
        try:
            new_status_enum = WithdrawalStatus(new_status.lower())
        except ValueError:
            raise InvalidStatusTransitionError(f"Unknown withdrawal status: '{new_status}'.")

        # Lock withdrawal row
        withdrawal = self._withdrawal_repo.get_by_id_for_update(withdrawal_id)
        old_status = withdrawal.status

        # Validate transition
        allowed = _VALID_TRANSITIONS.get(old_status, set())
        if new_status_enum not in allowed:
            raise InvalidStatusTransitionError(
                f"Cannot transition withdrawal from '{old_status.value}' to '{new_status_enum.value}'.",
                details={"allowed": [s.value for s in allowed]},
            )

        # Update status
        self._withdrawal_repo.update_status(
            withdrawal, new_status_enum, failure_reason, bank_reference
        )

        # Post-transition side effects
        if new_status_enum == WithdrawalStatus.SUCCESS:
            self._user_repo.update_last_withdrawal(withdrawal.user_id, datetime.now(timezone.utc))
            log.info(
                "withdrawal.success",
                withdrawal_id=withdrawal_id,
                user_id=withdrawal.user_id,
                amount=withdrawal.amount,
            )
        elif new_status_enum in FAILED_WITHDRAWAL_STATUSES:
            self._restore_balance(withdrawal, reason=failure_reason)

        # Audit
        self._audit.log_withdrawal_status_changed(
            withdrawal_id, old_status.value, new_status_enum.value, failure_reason
        )

        db.session.commit()
        return withdrawal.to_dict()

    # ── Private helpers ───────────────────────────────────────────────────────

    def _check_cooldown(self, user) -> None:
        """Raise WithdrawalCooldownError if the user is within the cooldown window."""
        last = user.last_withdrawal_at
        if last is None:
            return

        # Ensure timezone-aware comparison
        now = datetime.now(timezone.utc)
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)

        elapsed = now - last
        required = timedelta(hours=self._cooldown_hours)
        if elapsed < required:
            remaining_seconds = int((required - elapsed).total_seconds())
            raise WithdrawalCooldownError(
                f"Withdrawal not allowed yet. Please wait {remaining_seconds // 3600}h "
                f"{(remaining_seconds % 3600) // 60}m.",
                details={
                    "last_withdrawal_at": last.isoformat(),
                    "cooldown_hours": self._cooldown_hours,
                    "remaining_seconds": remaining_seconds,
                },
            )

    def _restore_balance(self, withdrawal, reason: str | None = None) -> None:
        """
        Credit the withdrawal amount back to the user's balance.
        Idempotent: checks balance_restored flag before acting.
        """
        if withdrawal.balance_restored:
            log.warning(
                "withdrawal.restore_skipped_already_done",
                withdrawal_id=withdrawal.id,
            )
            return

        self._user_repo.credit_balance(withdrawal.user_id, withdrawal.amount)
        self._withdrawal_repo.mark_balance_restored(withdrawal)
        self._audit.log_balance_restored("withdrawal", withdrawal.id, withdrawal.amount)

        log.info(
            "withdrawal.balance_restored",
            withdrawal_id=withdrawal.id,
            user_id=withdrawal.user_id,
            amount=withdrawal.amount,
            reason=reason,
        )
