"""
schemas/payout_schema.py
-------------------------
Pydantic v2 schemas for Payout endpoints.
"""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


class UpdatePayoutStatusRequest(BaseModel):
    """PUT /api/payouts/{id}/status request body."""

    status: Literal["processing", "success", "failed", "cancelled", "rejected"] = Field(
        ..., description="New payout status."
    )
    failure_reason: Optional[str] = Field(None, max_length=500)
    reference: Optional[str] = Field(None, max_length=200)


class PayoutFilterParams(BaseModel):
    """Query params for GET /api/payouts."""

    user_id: Optional[str] = None
    payout_type: Optional[Literal["advance", "final"]] = None
    status: Optional[Literal["pending", "processing", "success", "failed", "cancelled", "rejected"]] = None
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
