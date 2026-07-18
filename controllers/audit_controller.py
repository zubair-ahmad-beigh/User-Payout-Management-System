"""
controllers/audit_controller.py
---------------------------------
HTTP layer for Audit Log queries.
"""

from __future__ import annotations

from flask import request as flask_request

from services.audit_service import AuditService
from utils.exceptions import PayoutSystemError
from utils.response import success_response, error_response, paginated_response
from utils.pagination import get_pagination_params
from utils.logger import get_logger

log = get_logger(__name__)


def _handle_exception(exc: Exception) -> tuple:
    if isinstance(exc, PayoutSystemError):
        return error_response(exc.message, exc.error_code, exc.http_status, exc.details)
    log.error("audit_controller.unexpected_error", error=str(exc), exc_info=True)
    return error_response("An unexpected error occurred.", "INTERNAL_ERROR", 500)


def get_audit_logs():
    """
    GET /api/audit
    Query audit logs with optional filters.
    ---
    tags:
      - Audit
    parameters:
      - name: entity_type
        in: query
        schema:
          type: string
          enum: [sale, payout, withdrawal, adjustment_ledger]
      - name: action
        in: query
        schema:
          type: string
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
        description: Paginated audit log entries.
    """
    try:
        page, page_size = get_pagination_params()
        entity_type = flask_request.args.get("entity_type")
        action = flask_request.args.get("action")

        svc = AuditService()
        items, total = svc.get_all(
            entity_type=entity_type,
            action=action,
            page=page,
            page_size=page_size,
        )
        return paginated_response([i.to_dict() for i in items], total, page, page_size)
    except Exception as exc:
        return _handle_exception(exc)


def get_entity_audit_log(entity_type: str, entity_id: str):
    """
    GET /api/audit/{entity_type}/{entity_id}
    Get audit history for a specific entity.
    ---
    tags:
      - Audit
    parameters:
      - name: entity_type
        in: path
        required: true
        schema:
          type: string
      - name: entity_id
        in: path
        required: true
        schema:
          type: string
    responses:
      200:
        description: Audit entries for the entity.
    """
    try:
        page, page_size = get_pagination_params()
        svc = AuditService()
        items, total = svc.get_by_entity(
            entity_type=entity_type,
            entity_id=entity_id,
            page=page,
            page_size=page_size,
        )
        return paginated_response([i.to_dict() for i in items], total, page, page_size)
    except Exception as exc:
        return _handle_exception(exc)
