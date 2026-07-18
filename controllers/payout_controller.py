"""
controllers/payout_controller.py
----------------------------------
HTTP layer for Payout operations.
"""

from __future__ import annotations

from flask import current_app, request as flask_request
from pydantic import ValidationError as PydanticValidationError

from models.payout import PayoutType, PayoutStatus, FAILED_PAYOUT_STATUSES
from repositories.payout_repository import PayoutRepository
from repositories.user_repository import UserRepository
from services.advance_payout_service import AdvancePayoutService
from services.audit_service import AuditService
from schemas.payout_schema import UpdatePayoutStatusRequest
from utils.exceptions import PayoutSystemError
from utils.response import success_response, error_response, paginated_response
from utils.pagination import get_pagination_params
from utils.logger import get_logger
from database import db

log = get_logger(__name__)


def _handle_exception(exc: Exception) -> tuple:
    if isinstance(exc, PayoutSystemError):
        return error_response(exc.message, exc.error_code, exc.http_status, exc.details)
    log.error("payout_controller.unexpected_error", error=str(exc), exc_info=True)
    return error_response("An unexpected error occurred.", "INTERNAL_ERROR", 500)


def run_advance_payout():
    """
    POST /api/payouts/advance
    Trigger the advance payout batch job (10% of all pending unpaid sales).
    ---
    tags:
      - Payouts
    summary: Run advance payout batch.
    responses:
      200:
        description: Batch completed with summary of processed/skipped/failed.
        content:
          application/json:
            example:
              success: true
              data:
                processed: 5
                skipped: 2
                failed: 0
    """
    try:
        advance_percent = current_app.config.get("ADVANCE_PAYOUT_PERCENT", 10.0)
        svc = AdvancePayoutService(advance_percent=advance_percent)
        result = svc.run_batch()
        return success_response(result, "Advance payout batch completed.")
    except Exception as exc:
        db.session.rollback()
        return _handle_exception(exc)


def get_payouts():
    """
    GET /api/payouts
    List payouts with optional filters.
    ---
    tags:
      - Payouts
    parameters:
      - name: status
        in: query
        schema:
          type: string
          enum: [pending, processing, success, failed, cancelled, rejected]
      - name: page
        in: query
        schema:
          type: integer
          default: 1
      - name: page_size
        in: query
        schema:
          type: integer
          default: 20
    responses:
      200:
        description: Paginated payout list.
    """
    try:
        page, page_size = get_pagination_params()
        status_str = flask_request.args.get("status")
        status = PayoutStatus(status_str) if status_str else None

        payout_repo = PayoutRepository()
        items, total = payout_repo.list_all(page=page, page_size=page_size, status=status)
        return paginated_response([p.to_dict() for p in items], total, page, page_size)
    except Exception as exc:
        return _handle_exception(exc)


def get_payout(payout_id: str):
    """
    GET /api/payouts/{payout_id}
    Get a specific payout record.
    ---
    tags:
      - Payouts
    parameters:
      - name: payout_id
        in: path
        required: true
        schema:
          type: string
    responses:
      200:
        description: Payout details.
      404:
        description: Not found.
    """
    try:
        payout_repo = PayoutRepository()
        payout = payout_repo.get_by_id(payout_id)
        return success_response(payout.to_dict())
    except Exception as exc:
        return _handle_exception(exc)


def update_payout_status(payout_id: str):
    """
    PUT /api/payouts/{payout_id}/status
    Update payout status (payment gateway webhook or admin action).
    ---
    tags:
      - Payouts
    parameters:
      - name: payout_id
        in: path
        required: true
        schema:
          type: string
    requestBody:
      required: true
      content:
        application/json:
          schema:
            type: object
            required: [status]
            properties:
              status:
                type: string
                enum: [processing, success, failed, cancelled, rejected]
                example: failed
              failure_reason:
                type: string
                example: "Bank transfer rejected"
              reference:
                type: string
                example: "PG-TXN-98765"
    responses:
      200:
        description: Status updated. If failed/cancelled/rejected, balance is restored.
      422:
        description: Invalid transition or validation error.
    """
    try:
        body = flask_request.get_json(force=True) or {}
        data = UpdatePayoutStatusRequest(**body)
    except PydanticValidationError as exc:
        return error_response("Validation failed.", "VALIDATION_ERROR", 422,
                              {"errors": exc.errors()})

    try:
        payout_repo = PayoutRepository()
        user_repo = UserRepository()
        audit = AuditService()

        payout = payout_repo.get_by_id(payout_id)
        old_status = payout.status
        new_status_enum = PayoutStatus(data.status)

        payout_repo.update_status(
            payout, new_status_enum,
            failure_reason=data.failure_reason,
            reference=data.reference,
        )

        # Failure recovery (Question 2): credit balance back on failure states
        if new_status_enum in FAILED_PAYOUT_STATUSES:
            user_repo.credit_balance(payout.user_id, payout.amount)
            audit.log_balance_restored("payout", payout_id, payout.amount)
            log.info(
                "payout.balance_restored",
                payout_id=payout_id,
                user_id=payout.user_id,
                amount=payout.amount,
            )

        audit.log_payout_status_changed(
            payout_id, old_status.value, new_status_enum.value, data.failure_reason
        )
        db.session.commit()
        return success_response(payout.to_dict(), "Payout status updated.")

    except Exception as exc:
        db.session.rollback()
        return _handle_exception(exc)
