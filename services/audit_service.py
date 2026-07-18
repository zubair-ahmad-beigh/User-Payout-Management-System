"""
services/audit_service.py
--------------------------
Thin wrapper around AuditLogRepository that provides domain-aware helpers.
Services call these methods instead of the repository directly so that
the audit semantics are centralised.
"""

from __future__ import annotations

from repositories.audit_log_repository import AuditLogRepository
from utils.logger import get_logger

log = get_logger(__name__)


class AuditService:
    """Append structured audit events."""

    def __init__(self, audit_repo: AuditLogRepository | None = None) -> None:
        self._repo = audit_repo or AuditLogRepository()

    def log_sale_created(self, sale_id: str, data: dict) -> None:
        self._repo.append(
            entity_type="sale",
            entity_id=sale_id,
            action="CREATED",
            new_value=data,
            description="Sale record created.",
        )

    def log_sale_status_changed(
        self, sale_id: str, old_status: str, new_status: str, actor_id: str | None = None
    ) -> None:
        self._repo.append(
            entity_type="sale",
            entity_id=sale_id,
            action="STATUS_CHANGED",
            actor_id=actor_id,
            actor_type="admin" if actor_id else "system",
            old_value={"status": old_status},
            new_value={"status": new_status},
            description=f"Sale status changed from {old_status} to {new_status}.",
        )

    def log_advance_payout(self, payout_id: str, sale_id: str, amount: float) -> None:
        self._repo.append(
            entity_type="payout",
            entity_id=payout_id,
            action="ADVANCE_PAYOUT_CREATED",
            actor_type="system",
            new_value={"sale_id": sale_id, "amount": amount},
            description=f"Advance payout of ₹{amount} created for sale {sale_id}.",
        )

    def log_final_payout(self, payout_id: str, sale_id: str, amount: float) -> None:
        self._repo.append(
            entity_type="payout",
            entity_id=payout_id,
            action="FINAL_PAYOUT_CREATED",
            actor_type="system",
            new_value={"sale_id": sale_id, "amount": amount},
            description=f"Final payout of ₹{amount} created for sale {sale_id}.",
        )

    def log_payout_status_changed(
        self,
        payout_id: str,
        old_status: str,
        new_status: str,
        reason: str | None = None,
    ) -> None:
        self._repo.append(
            entity_type="payout",
            entity_id=payout_id,
            action="STATUS_CHANGED",
            old_value={"status": old_status},
            new_value={"status": new_status, "reason": reason},
            description=f"Payout status: {old_status} → {new_status}.",
        )

    def log_withdrawal_created(self, withdrawal_id: str, user_id: str, amount: float) -> None:
        self._repo.append(
            entity_type="withdrawal",
            entity_id=withdrawal_id,
            action="CREATED",
            actor_type="user",
            actor_id=user_id,
            new_value={"amount": amount},
            description=f"Withdrawal of ₹{amount} requested.",
        )

    def log_withdrawal_status_changed(
        self,
        withdrawal_id: str,
        old_status: str,
        new_status: str,
        reason: str | None = None,
    ) -> None:
        self._repo.append(
            entity_type="withdrawal",
            entity_id=withdrawal_id,
            action="STATUS_CHANGED",
            old_value={"status": old_status},
            new_value={"status": new_status, "reason": reason},
            description=f"Withdrawal status: {old_status} → {new_status}.",
        )

    def log_balance_restored(self, entity_type: str, entity_id: str, amount: float) -> None:
        self._repo.append(
            entity_type=entity_type,
            entity_id=entity_id,
            action="BALANCE_RESTORED",
            actor_type="system",
            new_value={"amount_restored": amount},
            description=f"₹{amount} credited back due to {entity_type} failure.",
        )

    def log_adjustment_created(
        self, adj_id: str, user_id: str, amount: float, adj_type: str
    ) -> None:
        self._repo.append(
            entity_type="adjustment_ledger",
            entity_id=adj_id,
            action="ADJUSTMENT_CREATED",
            actor_type="system",
            new_value={"user_id": user_id, "amount": amount, "type": adj_type},
            description=f"Adjustment {adj_type} of ₹{amount} created for user {user_id}.",
        )

    def get_all(
        self,
        entity_type: str | None = None,
        action: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list, int]:
        return self._repo.list_all(
            entity_type=entity_type, action=action, page=page, page_size=page_size
        )

    def get_by_entity(
        self, entity_type: str, entity_id: str, page: int = 1, page_size: int = 20
    ) -> tuple[list, int]:
        return self._repo.get_by_entity(
            entity_type=entity_type, entity_id=entity_id, page=page, page_size=page_size
        )
