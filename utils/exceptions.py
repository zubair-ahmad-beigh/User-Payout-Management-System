"""
utils/exceptions.py
-------------------
Custom exception hierarchy for the payout system.

Using domain-specific exceptions instead of generic ones:
  1. Allows controllers to map exceptions to HTTP status codes cleanly.
  2. Prevents leaking raw DB errors to API consumers.
  3. Enables structured logging with exception context.
"""

from __future__ import annotations


class PayoutSystemError(Exception):
    """Base exception for all payout system errors."""

    http_status: int = 500
    error_code: str = "INTERNAL_ERROR"

    def __init__(self, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


# ─── 4xx Client Errors ────────────────────────────────────────────────────────


class ValidationError(PayoutSystemError):
    """Request payload failed schema validation."""

    http_status = 422
    error_code = "VALIDATION_ERROR"


class NotFoundError(PayoutSystemError):
    """Requested resource does not exist."""

    http_status = 404
    error_code = "NOT_FOUND"


class ConflictError(PayoutSystemError):
    """Action would create a duplicate or invalid state transition."""

    http_status = 409
    error_code = "CONFLICT"


class ForbiddenError(PayoutSystemError):
    """Caller is not allowed to perform this action."""

    http_status = 403
    error_code = "FORBIDDEN"


class WithdrawalCooldownError(PayoutSystemError):
    """User requested withdrawal within 24-hour cooldown window."""

    http_status = 429
    error_code = "WITHDRAWAL_COOLDOWN"


class InsufficientBalanceError(PayoutSystemError):
    """User does not have enough withdrawable balance."""

    http_status = 422
    error_code = "INSUFFICIENT_BALANCE"


class InvalidStatusTransitionError(PayoutSystemError):
    """Attempted state transition is not permitted by the state machine."""

    http_status = 422
    error_code = "INVALID_STATUS_TRANSITION"


class DuplicateAdvancePayoutError(PayoutSystemError):
    """An advance payout was attempted for a sale that already received one."""

    http_status = 409
    error_code = "DUPLICATE_ADVANCE_PAYOUT"


class AlreadyReconciledError(PayoutSystemError):
    """Reconciliation attempted on a sale that is not in PENDING state."""

    http_status = 409
    error_code = "ALREADY_RECONCILED"


# ─── 5xx Server Errors ────────────────────────────────────────────────────────


class DatabaseError(PayoutSystemError):
    """Unexpected database error."""

    http_status = 500
    error_code = "DATABASE_ERROR"


class ConcurrencyError(PayoutSystemError):
    """Optimistic lock conflict — client should retry."""

    http_status = 409
    error_code = "CONCURRENCY_CONFLICT"
