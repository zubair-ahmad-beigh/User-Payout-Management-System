"""
controllers/user_controller.py
--------------------------------
HTTP layer for User and Brand operations.
"""

from __future__ import annotations

from flask import request as flask_request
from pydantic import ValidationError as PydanticValidationError

from repositories.user_repository import UserRepository
from repositories.brand_repository import BrandRepository
from services.balance_service import BalanceService
from schemas.user_schema import CreateUserRequest, CreateBrandRequest
from utils.exceptions import PayoutSystemError
from utils.response import success_response, error_response, paginated_response
from utils.pagination import get_pagination_params
from utils.logger import get_logger
from database import db

log = get_logger(__name__)


def _handle_exception(exc: Exception) -> tuple:
    if isinstance(exc, PayoutSystemError):
        return error_response(exc.message, exc.error_code, exc.http_status, exc.details)
    log.error("user_controller.unexpected_error", error=str(exc), exc_info=True)
    return error_response("An unexpected error occurred.", "INTERNAL_ERROR", 500)


# ── Users ─────────────────────────────────────────────────────────────────────


def create_user():
    """
    POST /api/users
    Create a new affiliate user.
    ---
    tags:
      - Users
    requestBody:
      required: true
      content:
        application/json:
          schema:
            type: object
            required: [name, email]
            properties:
              name:
                type: string
                example: "Alice Smith"
              email:
                type: string
                example: "alice@example.com"
    responses:
      201:
        description: User created.
      409:
        description: Email already registered.
    """
    try:
        body = flask_request.get_json(force=True) or {}
        data = CreateUserRequest(**body)
    except PydanticValidationError as exc:
        return error_response("Validation failed.", "VALIDATION_ERROR", 422,
                              {"errors": exc.errors()})

    try:
        user_repo = UserRepository()
        existing = user_repo.get_by_email(data.email)
        if existing:
            from utils.exceptions import ConflictError
            raise ConflictError(f"Email '{data.email}' is already registered.")
        user = user_repo.create(name=data.name, email=str(data.email))
        db.session.commit()
        log.info("user.created", user_id=user.id, email=data.email)
        return success_response(user.to_dict(), "User created successfully.", 201)
    except Exception as exc:
        db.session.rollback()
        return _handle_exception(exc)


def get_users():
    """
    GET /api/users
    List all users.
    ---
    tags:
      - Users
    parameters:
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
        description: Paginated user list.
    """
    try:
        page, page_size = get_pagination_params()
        user_repo = UserRepository()
        items, total = user_repo.list_all(page=page, page_size=page_size)
        return paginated_response([u.to_dict() for u in items], total, page, page_size)
    except Exception as exc:
        return _handle_exception(exc)


def get_user(user_id: str):
    """
    GET /api/users/{user_id}
    Get a specific user.
    ---
    tags:
      - Users
    parameters:
      - name: user_id
        in: path
        required: true
        schema:
          type: string
    responses:
      200:
        description: User details.
      404:
        description: Not found.
    """
    try:
        user_repo = UserRepository()
        user = user_repo.get_by_id(user_id)
        return success_response(user.to_dict())
    except Exception as exc:
        return _handle_exception(exc)


def get_user_balance(user_id: str):
    """
    GET /api/users/{user_id}/balance
    Get user's current balance breakdown.
    ---
    tags:
      - Users
    parameters:
      - name: user_id
        in: path
        required: true
        schema:
          type: string
    responses:
      200:
        description: Balance summary including carry-forward adjustments.
        content:
          application/json:
            example:
              success: true
              data:
                user_id: "usr_abc123"
                withdrawable_balance: 27.00
                carry_forward_adjustment: -5.00
                net_withdrawable: 22.00
                pending_debit_adjustments: 5.00
    """
    try:
        svc = BalanceService()
        balance = svc.get_balance(user_id)
        return success_response(balance)
    except Exception as exc:
        return _handle_exception(exc)


def get_user_ledger(user_id: str):
    """
    GET /api/users/{user_id}/ledger
    Get user's adjustment ledger (carry-forward history).
    ---
    tags:
      - Users
    parameters:
      - name: user_id
        in: path
        required: true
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
        description: Paginated ledger entries.
    """
    try:
        page, page_size = get_pagination_params()
        svc = BalanceService()
        items, total = svc.get_ledger(user_id, page=page, page_size=page_size)
        return paginated_response(items, total, page, page_size)
    except Exception as exc:
        return _handle_exception(exc)


# ── Brands ────────────────────────────────────────────────────────────────────


def create_brand():
    """
    POST /api/brands
    Create a new brand.
    ---
    tags:
      - Brands
    requestBody:
      required: true
      content:
        application/json:
          schema:
            type: object
            required: [name]
            properties:
              name:
                type: string
                example: "TechCorp"
              description:
                type: string
                example: "Leading technology brand"
    responses:
      201:
        description: Brand created.
      409:
        description: Brand name already exists.
    """
    try:
        body = flask_request.get_json(force=True) or {}
        data = CreateBrandRequest(**body)
    except PydanticValidationError as exc:
        return error_response("Validation failed.", "VALIDATION_ERROR", 422,
                              {"errors": exc.errors()})

    try:
        brand_repo = BrandRepository()
        brand = brand_repo.create(name=data.name, description=data.description)
        db.session.commit()
        return success_response(brand.to_dict(), "Brand created successfully.", 201)
    except Exception as exc:
        db.session.rollback()
        return _handle_exception(exc)


def get_brands():
    """
    GET /api/brands
    List all brands.
    ---
    tags:
      - Brands
    responses:
      200:
        description: Paginated brand list.
    """
    try:
        page, page_size = get_pagination_params()
        brand_repo = BrandRepository()
        items, total = brand_repo.list_all(page=page, page_size=page_size)
        return paginated_response([b.to_dict() for b in items], total, page, page_size)
    except Exception as exc:
        return _handle_exception(exc)
