"""
services/reconciliation_service.py
-------------------------------------
ReconciliationService — handles admin-initiated sale status transitions.

Business rules:
  PENDING → APPROVED:
    net_payout = earning - advance_amount_already_paid
    Credit net_payout to user balance (after consuming any pending debits).

  PENDING → REJECTED:
    The advance that was paid must be recovered.
    Create a DEBIT entry in AdjustmentLedger for the advance_amount.
    This debit is consumed from future payouts.
    The user's carry_forward_adjustment is updated so GET /balance reflects
    the true net-of-adjustments picture.

Safeguards:
  - Double reconciliation is blocked: only PENDING sales can be reconciled.
  - Raises AlreadyReconciledError if the sale is already APPROVED/REJECTED.
  - All DB operations are flushed before commit — the controller commits.
"""

from __future__ import annotations

from datetime import datetime, timezone

from database import db
from models.sale import SaleStatus
from models.payout import PayoutType, PayoutStatus
from repositories.sale_repository import SaleRepository
from repositories.payout_repository import PayoutRepository
from repositories.user_repository import UserRepository
from repositories.adjustment_ledger_repository import AdjustmentLedgerRepository
from services.audit_service import AuditService
from utils.exceptions import AlreadyReconciledError, InvalidStatusTransitionError
from utils.logger import get_logger

log = get_logger(__name__)

# Only PENDING sales can be reconciled
_RECONCILABLE_STATUSES = {SaleStatus.PENDING}


class ReconciliationService:
    """Handles admin reconciliation of pending sales."""

    def __init__(
        self,
        sale_repo: SaleRepository | None = None,
        payout_repo: PayoutRepository | None = None,
        user_repo: UserRepository | None = None,
        adj_repo: AdjustmentLedgerRepository | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._sale_repo = sale_repo or SaleRepository()
        self._payout_repo = payout_repo or PayoutRepository()
        self._user_repo = user_repo or UserRepository()
        self._adj_repo = adj_repo or AdjustmentLedgerRepository()
        self._audit = audit_service or AuditService()

    def reconcile(
        self,
        sale_id: str,
        new_status: str,
        notes: str | None = None,
        actor_id: str | None = None,
    ) -> dict:
        """
        Reconcile a sale by changing its status.

        Args:
            sale_id    : ID of the sale to reconcile.
            new_status : "approved" or "rejected".
            notes      : Optional admin note.
            actor_id   : Admin user performing the action.

        Returns:
            Summary dict with payout/adjustment details.
        """
        try:
            new_status_enum = SaleStatus(new_status.lower())
        except ValueError:
            raise InvalidStatusTransitionError(
                f"Invalid status '{new_status}'. Must be 'approved' or 'rejected'."
            )

        if new_status_enum not in {SaleStatus.APPROVED, SaleStatus.REJECTED}:
            raise InvalidStatusTransitionError(
                "Reconciliation only accepts 'approved' or 'rejected'."
            )

        # Acquire write lock on sale
        sale = self._sale_repo.get_by_id_for_update(sale_id)

        if sale.status not in _RECONCILABLE_STATUSES:
            raise AlreadyReconciledError(
                f"Sale '{sale_id}' is already in '{sale.status.value}' state and cannot be reconciled again."
            )

        old_status = sale.status.value

        if new_status_enum == SaleStatus.APPROVED:
            result = self._approve(sale, notes)
        else:
            result = self._reject(sale, notes)

        # Update sale status
        self._sale_repo.update_status(sale, new_status_enum, notes)

        # Audit trail
        self._audit.log_sale_status_changed(sale_id, old_status, new_status_enum.value, actor_id)

        db.session.commit()
        log.info(
            "reconciliation.complete",
            sale_id=sale_id,
            old_status=old_status,
            new_status=new_status_enum.value,
            actor_id=actor_id,
        )
        return result

    # ── Private helpers ───────────────────────────────────────────────────────

    def _approve(self, sale, notes: str | None) -> dict:
        """
        PENDING → APPROVED:
        Credit (earning - advance_paid) to user balance.
        """
        net_payout = round(sale.earning - sale.advance_amount, 2)

        if net_payout <= 0:
            # Edge case: advance_amount >= earning (shouldn't happen with 10% rule)
            log.warning(
                "reconciliation.approved_zero_net",
                sale_id=sale.id,
                earning=sale.earning,
                advance=sale.advance_amount,
            )
            return {
                "action": "approved",
                "sale_id": sale.id,
                "earning": sale.earning,
                "advance_paid": sale.advance_amount,
                "net_payout": 0.0,
                "payout_id": None,
            }

        # Consume pending debits first
        net_after_adj = self._consume_pending_debits(sale.user_id, net_payout)

        payout = self._payout_repo.create(
            user_id=sale.user_id,
            amount=net_after_adj,
            payout_type=PayoutType.FINAL,
            sale_id=sale.id,
        )
        self._payout_repo.update_status(payout, PayoutStatus.SUCCESS)

        if net_after_adj > 0:
            self._user_repo.credit_balance(sale.user_id, net_after_adj)

        self._audit.log_final_payout(payout.id, sale.id, net_after_adj)

        log.info(
            "reconciliation.approved",
            sale_id=sale.id,
            net_payout=net_payout,
            net_after_adj=net_after_adj,
            payout_id=payout.id,
        )
        return {
            "action": "approved",
            "sale_id": sale.id,
            "earning": sale.earning,
            "advance_paid": sale.advance_amount,
            "net_payout": net_payout,
            "net_after_adjustments": net_after_adj,
            "payout_id": payout.id,
        }

    def _reject(self, sale, notes: str | None) -> dict:
        """
        PENDING → REJECTED:
        Create a DEBIT adjustment for the advance amount paid.
        Update carry_forward on the user record.
        """
        advance = sale.advance_amount

        # Idempotency: check if a debit for this sale already exists
        existing_adj = self._adj_repo.get_pending_debit_for_sale(sale.id)
        if existing_adj:
            log.warning(
                "reconciliation.rejected_adjustment_exists",
                sale_id=sale.id,
                adj_id=existing_adj.id,
            )
            adj = existing_adj
        else:
            adj = self._adj_repo.create_debit(
                user_id=sale.user_id,
                amount=advance,
                sale_id=sale.id,
                description=f"Recovery of advance payout for rejected sale {sale.id}.",
            )
            self._audit.log_adjustment_created(
                adj.id, sale.user_id, advance, "debit"
            )

        # Update carry_forward so balance endpoint shows accurate picture
        if advance > 0:
            self._user_repo.apply_carry_forward(sale.user_id, -advance)

        log.info(
            "reconciliation.rejected",
            sale_id=sale.id,
            advance_recovered=advance,
            adj_id=adj.id,
        )
        return {
            "action": "rejected",
            "sale_id": sale.id,
            "advance_recovered": advance,
            "adjustment_id": adj.id,
            "message": "Negative adjustment created. Will be deducted from future payouts.",
        }

    def _consume_pending_debits(self, user_id: str, gross: float) -> float:
        """
        Deduct pending DEBIT adjustments from the payout amount.
        Returns net amount (>= 0) to credit.
        """
        debits = self._adj_repo.get_pending_debits_for_user(user_id)
        remaining = gross

        for adj in debits:
            if remaining <= 0:
                break
            if adj.amount <= remaining:
                remaining = round(remaining - adj.amount, 2)
                self._adj_repo.mark_applied(adj)
                # Also correct carry_forward
                self._user_repo.apply_carry_forward(user_id, adj.amount)
            else:
                adj.amount = round(adj.amount - remaining, 2)
                self._user_repo.apply_carry_forward(user_id, remaining)
                db.session.flush()
                remaining = 0.0

        return max(remaining, 0.0)
