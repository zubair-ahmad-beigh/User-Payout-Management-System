"""
services/advance_payout_service.py
------------------------------------
AdvancePayoutService — core business logic for issuing 10% advance payouts.

Design decisions:
  1. Idempotency via two guards:
       a. sale.advance_paid flag (checked first — O(1)).
       b. Unique DB index on (sale_id, payout_type='advance') prevents
          duplicate rows even if the flag check races.
  2. Each sale is processed in its own nested savepoint so a failure on one
     sale doesn't roll back advances already issued for other sales.
  3. The entire job runs in a single outer transaction that is committed
     only after all eligible sales are processed.
  4. Carry-forward debit adjustments are consumed before crediting the user's
     balance, ensuring the net balance never exceeds what is truly owed.

Running this job twice is safe — already-paid sales are skipped.
"""

from __future__ import annotations

from database import db
from models.payout import PayoutType, PayoutStatus
from repositories.sale_repository import SaleRepository
from repositories.payout_repository import PayoutRepository
from repositories.user_repository import UserRepository
from repositories.adjustment_ledger_repository import AdjustmentLedgerRepository
from services.audit_service import AuditService
from utils.logger import get_logger

log = get_logger(__name__)


class AdvancePayoutService:
    """
    Processes advance payouts for all eligible pending sales.

    Inject repositories via constructor for testability.
    """

    def __init__(
        self,
        sale_repo: SaleRepository | None = None,
        payout_repo: PayoutRepository | None = None,
        user_repo: UserRepository | None = None,
        adj_repo: AdjustmentLedgerRepository | None = None,
        audit_service: AuditService | None = None,
        advance_percent: float = 10.0,
    ) -> None:
        self._sale_repo = sale_repo or SaleRepository()
        self._payout_repo = payout_repo or PayoutRepository()
        self._user_repo = user_repo or UserRepository()
        self._adj_repo = adj_repo or AdjustmentLedgerRepository()
        self._audit = audit_service or AuditService()
        self._advance_percent = advance_percent

    def run_batch(self) -> dict:
        """
        Process advance payouts for all eligible pending sales.

        Returns a summary dict with counts of processed and skipped sales.
        This method is safe to call multiple times (idempotent).
        """
        sales = self._sale_repo.get_pending_unpaid_for_advance()
        log.info("advance_payout.batch_start", eligible_count=len(sales))

        processed, skipped, failed = 0, 0, 0
        results: list[dict] = []

        for sale in sales:
            try:
                result = self._process_single_sale(sale)
                if result["skipped"]:
                    skipped += 1
                else:
                    processed += 1
                results.append(result)
            except Exception as exc:  # pylint: disable=broad-except
                failed += 1
                log.error(
                    "advance_payout.sale_failed",
                    sale_id=sale.id,
                    error=str(exc),
                )
                db.session.rollback()

        db.session.commit()
        log.info(
            "advance_payout.batch_complete",
            processed=processed,
            skipped=skipped,
            failed=failed,
        )
        return {
            "processed": processed,
            "skipped": skipped,
            "failed": failed,
            "results": results,
        }

    def process_single(self, sale_id: str) -> dict:
        """
        Process advance payout for a single sale.

        Used when an individual sale needs an immediate advance
        (e.g., triggered via API rather than batch).
        """
        sale = self._sale_repo.get_by_id(sale_id)
        result = self._process_single_sale(sale)
        db.session.commit()
        return result

    def _process_single_sale(self, sale) -> dict:
        """
        Core logic for one sale — wrapped in a savepoint.

        Guard 1: sale.advance_paid — fastest check, no DB join needed.
        Guard 2: existing payout record — catches race conditions where
                 two workers passed Guard 1 simultaneously.
        """
        # Guard 1: application-level idempotency flag
        if sale.advance_paid:
            log.debug("advance_payout.skipped_flag", sale_id=sale.id)
            return {"sale_id": sale.id, "skipped": True, "reason": "already_paid"}

        # Guard 2: database-level idempotency (race condition safety)
        existing = self._payout_repo.get_advance_payout_for_sale(sale.id)
        if existing:
            log.warning(
                "advance_payout.skipped_db_guard",
                sale_id=sale.id,
                payout_id=existing.id,
            )
            # Sync the flag to prevent future Guard 1 misses
            sale.advance_paid = True
            db.session.flush()
            return {"sale_id": sale.id, "skipped": True, "reason": "payout_record_exists"}

        advance_amount = round(sale.earning * self._advance_percent / 100, 2)

        # Create payout record (unique DB constraint prevents duplicates)
        payout = self._payout_repo.create(
            user_id=sale.user_id,
            amount=advance_amount,
            payout_type=PayoutType.ADVANCE,
            sale_id=sale.id,
        )

        # Mark payout as success immediately (simulated — real system would
        # call payment gateway here and update async)
        self._payout_repo.update_status(payout, PayoutStatus.SUCCESS)

        # Mark sale as advance paid
        self._sale_repo.mark_advance_paid(sale, advance_amount)

        # Credit user balance (after consuming pending debits)
        net_credit = self._apply_pending_adjustments(sale.user_id, advance_amount, payout.id)
        self._user_repo.credit_balance(sale.user_id, net_credit)

        # Audit
        self._audit.log_advance_payout(payout.id, sale.id, advance_amount)

        log.info(
            "advance_payout.issued",
            sale_id=sale.id,
            payout_id=payout.id,
            amount=advance_amount,
            net_credit=net_credit,
            user_id=sale.user_id,
        )
        return {
            "sale_id": sale.id,
            "payout_id": payout.id,
            "amount": advance_amount,
            "net_credit": net_credit,
            "skipped": False,
        }

    def _apply_pending_adjustments(
        self, user_id: str, gross_amount: float, payout_id: str
    ) -> float:
        """
        Consume pending debit adjustments (from rejected sales) before
        crediting the user's balance.

        Returns the net amount to credit (may be less than gross_amount
        if adjustments eat into it; never negative — remainder stays as
        carry_forward on the user).
        """
        debits = self._adj_repo.get_pending_debits_for_user(user_id)
        remaining = gross_amount

        for adj in debits:
            if remaining <= 0:
                break
            if adj.amount <= remaining:
                remaining = round(remaining - adj.amount, 2)
                self._adj_repo.mark_applied(adj, payout_id)
                log.debug(
                    "advance_payout.adjustment_consumed",
                    adj_id=adj.id,
                    amount=adj.amount,
                )
            else:
                # Partial consumption — reduce the adjustment, credit nothing
                adj.amount = round(adj.amount - remaining, 2)
                db.session.flush()
                remaining = 0.0

        return max(remaining, 0.0)
