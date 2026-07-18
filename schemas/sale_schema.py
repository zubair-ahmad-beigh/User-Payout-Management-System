"""
schemas/sale_schema.py
-----------------------
Pydantic v2 request/response schemas for Sale endpoints.
"""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator


class CreateSaleRequest(BaseModel):
    """POST /api/sales request body."""

    user_id: str = Field(..., description="UUID of the affiliate user.")
    brand_id: str = Field(..., description="UUID of the brand.")
    earning: float = Field(..., gt=0, description="Gross earning amount in INR (must be > 0).")
    reference_id: Optional[str] = Field(
        None, max_length=120, description="External merchant reference (optional, must be unique)."
    )
    notes: Optional[str] = Field(None, max_length=1000, description="Optional notes.")

    @field_validator("earning")
    @classmethod
    def earning_precision(cls, v: float) -> float:
        return round(v, 2)


class UpdateSaleStatusRequest(BaseModel):
    """PUT /api/sales/{id}/status request body."""

    status: Literal["approved", "rejected"] = Field(
        ..., description="New status. Must be 'approved' or 'rejected'."
    )
    notes: Optional[str] = Field(None, max_length=1000)
    actor_id: Optional[str] = Field(None, description="Admin user ID performing the action.")


class SaleFilterParams(BaseModel):
    """Query params for GET /api/sales."""

    status: Optional[Literal["pending", "approved", "rejected"]] = None
    user_id: Optional[str] = None
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
