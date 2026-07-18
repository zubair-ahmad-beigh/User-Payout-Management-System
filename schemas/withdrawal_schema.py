"""
schemas/withdrawal_schema.py
-----------------------------
Pydantic v2 schemas for Withdrawal endpoints.
"""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator


class CreateWithdrawalRequest(BaseModel):
    """POST /api/withdrawals request body."""

    user_id: str = Field(..., description="UUID of the user requesting withdrawal.")
    amount: float = Field(..., gt=0, description="Amount to withdraw in INR.")

    @field_validator("amount")
    @classmethod
    def amount_precision(cls, v: float) -> float:
        return round(v, 2)


class UpdateWithdrawalStatusRequest(BaseModel):
    """PUT /api/withdrawals/{id}/status request body."""

    status: Literal["processing", "success", "failed", "cancelled", "rejected"] = Field(
        ..., description="New withdrawal status."
    )
    failure_reason: Optional[str] = Field(None, max_length=500)
    bank_reference: Optional[str] = Field(None, max_length=200)
    actor_id: Optional[str] = Field(None)


class WithdrawalFilterParams(BaseModel):
    """Query params for GET /api/withdrawals."""

    user_id: Optional[str] = None
    status: Optional[Literal["pending", "processing", "success", "failed", "cancelled", "rejected"]] = None
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
