"""
controllers/sale_controller.py
--------------------------------
HTTP layer for Sale operations.

Responsibilities:
  - Parse and validate request body using Pydantic schemas.
  - Call the appropriate service or repository.
  - Shape the HTTP response using response helpers.
  - Map domain exceptions to HTTP status codes.

NO business logic here.
"""

from __future__ import annotations

from pydantic import ValidationError as PydanticValidationError

from models.sale import SaleStatus
from repositories.sale_repository import SaleRepository
from repositories.user_repository import UserRepository
from repositories.brand_repository import BrandRepository
from services.reconciliation_service import ReconciliationService
from services.audit_service import AuditService
from schemas.sale_schema import CreateSaleRequest, UpdateSaleStatusRequest
from utils.exceptions import PayoutSystemError, NotFoundError, ConflictError
from utils.response import success_response, error_response, paginated_response
from utils.pagination import get_pagination_params
from utils.logger import get_logger
from database import db

log = get_logger(__name__)


def _handle_exception(exc: Exception) -> tuple:
    """Map domain exceptions to HTTP responses."""
    if isinstance(exc, PayoutSystemError):
        return error_response(exc.message, exc.error_code, exc.http_status, exc.details)
    log.error("sale_controller.unexpected_error", error=str(exc), exc_info=True)
    return error_response("An unexpected error occurred.", "INTERNAL_ERROR", 500)


def create_sale():
    """
    POST /api/sales
    Create a new pending sale.
    ---
    tags:
      - Sales
    requestBody:
      required: true
      content:
        application/json:
          schema:
            type: object
            required: [user_id, brand_id, earning]
            properties:
              user_id:
                type: string
                example: "usr_abc123"
              brand_id:
                type: string
                example: "brd_xyz789"
              earning:
                type: number
                example: 30.00
              reference_id:
                type: string
                example: "ORD-20240101-001"
              notes:
                type: string
                example: "Summer sale commission"
    responses:
      201:
        description: Sale created successfully.
      422:
        description: Validation error.
      409:
        description: Duplicate reference_id.
    """
    from flask import request as flask_request
    try:
        body = flask_request.get_json(force=True) or {}
        data = CreateSaleRequest(**body)
    except PydanticValidationError as exc:
        return error_response("Validation failed.", "VALIDATION_ERROR", 422,
                              {"errors": exc.errors()})
    except Exception as exc:
        return error_response(str(exc), "INVALID_REQUEST", 400)

    try:
        # Validate FK existence
        user_repo = UserRepository()
        brand_repo = BrandRepository()
        user_repo.get_by_id(data.user_id)
        brand_repo.get_by_id(data.brand_id)

        sale_repo = SaleRepository()
        sale = sale_repo.create(
            user_id=data.user_id,
            brand_id=data.brand_id,
            earning=data.earning,
            reference_id=data.reference_id,
            notes=data.notes,
        )

        # Audit
        AuditService().log_sale_created(sale.id, sale.to_dict())

        db.session.commit()
        log.info("sale.created", sale_id=sale.id, user_id=data.user_id, earning=data.earning)
        return success_response(sale.to_dict(), "Sale created successfully.", 201)

    except Exception as exc:
        db.session.rollback()
        return _handle_exception(exc)


def get_sales():
    """
    GET /api/sales
    List all sales with optional filters.
    ---
    tags:
      - Sales
    parameters:
      - name: status
        in: query
        schema:
          type: string
          enum: [pending, approved, rejected]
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
        description: Paginated list of sales.
    """
    from flask import request as flask_request
    try:
        page, page_size = get_pagination_params()
        status_str = flask_request.args.get("status")
        status = SaleStatus(status_str) if status_str else None

        sale_repo = SaleRepository()
        items, total = sale_repo.list_all(status=status, page=page, page_size=page_size)
        return paginated_response([s.to_dict() for s in items], total, page, page_size)
    except Exception as exc:
        return _handle_exception(exc)


def get_sale(sale_id: str):
    """
    GET /api/sales/{sale_id}
    Get a specific sale by ID.
    ---
    tags:
      - Sales
    parameters:
      - name: sale_id
        in: path
        required: true
        schema:
          type: string
    responses:
      200:
        description: Sale details.
      404:
        description: Sale not found.
    """
    try:
        sale_repo = SaleRepository()
        sale = sale_repo.get_by_id(sale_id)
        return success_response(sale.to_dict())
    except Exception as exc:
        return _handle_exception(exc)


def update_sale_status(sale_id: str):
    """
    PUT /api/sales/{sale_id}/status
    Reconcile a sale (admin action).
    ---
    tags:
      - Sales
    parameters:
      - name: sale_id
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
                enum: [approved, rejected]
              notes:
                type: string
              actor_id:
                type: string
    responses:
      200:
        description: Sale reconciled successfully.
      409:
        description: Already reconciled.
      422:
        description: Invalid status transition.
    """
    from flask import request as flask_request
    try:
        body = flask_request.get_json(force=True) or {}
        data = UpdateSaleStatusRequest(**body)
    except PydanticValidationError as exc:
        return error_response("Validation failed.", "VALIDATION_ERROR", 422,
                              {"errors": exc.errors()})

    try:
        svc = ReconciliationService()
        result = svc.reconcile(
            sale_id=sale_id,
            new_status=data.status,
            notes=data.notes,
            actor_id=data.actor_id,
        )
        return success_response(result, "Sale reconciled successfully.")
    except Exception as exc:
        db.session.rollback()
        return _handle_exception(exc)
