"""
controllers/withdrawal_controller.py
--------------------------------------
HTTP layer for Withdrawal operations.
"""

from __future__ import annotations

from flask import request as flask_request
from pydantic import ValidationError as PydanticValidationError

from models.withdrawal import WithdrawalStatus
from repositories.withdrawal_repository import WithdrawalRepository
from services.withdrawal_service import WithdrawalService
from schemas.withdrawal_schema import CreateWithdrawalRequest, UpdateWithdrawalStatusRequest
from utils.exceptions import PayoutSystemError
from utils.response import success_response, error_response, paginated_response
from utils.pagination import get_pagination_params
from utils.logger import get_logger
from database import db

log = get_logger(__name__)


def _handle_exception(exc: Exception) -> tuple:
    if isinstance(exc, PayoutSystemError):
        return error_response(exc.message, exc.error_code, exc.http_status, exc.details)
    log.error("withdrawal_controller.unexpected_error", error=str(exc), exc_info=True)
    return error_response("An unexpected error occurred.", "INTERNAL_ERROR", 500)


def create_withdrawal():
    """
    POST /api/withdrawals
    Request a withdrawal for a user.
    ---
    tags:
      - Withdrawals
    requestBody:
      required: true
      content:
        application/json:
          schema:
            type: object
            required: [user_id, amount]
            properties:
              user_id:
                type: string
                example: "usr_abc123"
              amount:
                type: number
                example: 100.00
    responses:
      201:
        description: Withdrawal created. Balance debited.
      422:
        description: Insufficient balance or validation error.
      429:
        description: Withdrawal attempted within 24-hour cooldown.
    """
    try:
        body = flask_request.get_json(force=True) or {}
        data = CreateWithdrawalRequest(**body)
    except PydanticValidationError as exc:
        return error_response("Validation failed.", "VALIDATION_ERROR", 422,
                              {"errors": exc.errors()})

    try:
        from flask import current_app
        cooldown_hours = current_app.config.get("WITHDRAWAL_COOLDOWN_HOURS", 24)
        svc = WithdrawalService(cooldown_hours=cooldown_hours)
        result = svc.create_withdrawal(user_id=data.user_id, amount=data.amount)
        return success_response(result, "Withdrawal created successfully.", 201)
    except Exception as exc:
        db.session.rollback()
        return _handle_exception(exc)


def get_withdrawals():
    """
    GET /api/withdrawals
    List all withdrawals with optional filters.
    ---
    tags:
      - Withdrawals
    parameters:
      - name: user_id
        in: query
        schema:
          type: string
      - name: status
        in: query
        schema:
          type: string
          enum: [pending, processing, success, failed, cancelled, rejected]
      - name: page
        in: query
        schema:
          type: integer
      - name: page_size
        in: query
        schema:
          type: integer
    responses:
      200:
        description: Paginated withdrawal list.
    """
    try:
        page, page_size = get_pagination_params()
        status_str = flask_request.args.get("status")
        status = WithdrawalStatus(status_str) if status_str else None

        withdrawal_repo = WithdrawalRepository()
        items, total = withdrawal_repo.list_all(page=page, page_size=page_size, status=status)
        return paginated_response([w.to_dict() for w in items], total, page, page_size)
    except Exception as exc:
        return _handle_exception(exc)


def get_withdrawal(withdrawal_id: str):
    """
    GET /api/withdrawals/{withdrawal_id}
    Get a specific withdrawal.
    ---
    tags:
      - Withdrawals
    parameters:
      - name: withdrawal_id
        in: path
        required: true
        schema:
          type: string
    responses:
      200:
        description: Withdrawal details.
      404:
        description: Not found.
    """
    try:
        withdrawal_repo = WithdrawalRepository()
        w = withdrawal_repo.get_by_id(withdrawal_id)
        return success_response(w.to_dict())
    except Exception as exc:
        return _handle_exception(exc)


def update_withdrawal_status(withdrawal_id: str):
    """
    PUT /api/withdrawals/{withdrawal_id}/status
    Update withdrawal status (bank webhook / admin action).
    ---
    tags:
      - Withdrawals
    parameters:
      - name: withdrawal_id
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
                example: success
              failure_reason:
                type: string
              bank_reference:
                type: string
                example: "BNK-TXN-12345"
    responses:
      200:
        description: Status updated. If failed/cancelled/rejected, balance is restored.
      422:
        description: Invalid status transition.
    """
    try:
        body = flask_request.get_json(force=True) or {}
        data = UpdateWithdrawalStatusRequest(**body)
    except PydanticValidationError as exc:
        return error_response("Validation failed.", "VALIDATION_ERROR", 422,
                              {"errors": exc.errors()})

    try:
        from flask import current_app
        cooldown_hours = current_app.config.get("WITHDRAWAL_COOLDOWN_HOURS", 24)
        svc = WithdrawalService(cooldown_hours=cooldown_hours)
        result = svc.update_withdrawal_status(
            withdrawal_id=withdrawal_id,
            new_status=data.status,
            failure_reason=data.failure_reason,
            bank_reference=data.bank_reference,
            actor_id=data.actor_id,
        )
        return success_response(result, "Withdrawal status updated.")
    except Exception as exc:
        db.session.rollback()
        return _handle_exception(exc)
