"""
schemas/user_schema.py
-----------------------
Pydantic v2 schemas for User endpoints.
"""

from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field, EmailStr


class CreateUserRequest(BaseModel):
    """POST /api/users request body."""

    name: str = Field(..., min_length=1, max_length=150, description="User display name.")
    email: EmailStr = Field(..., description="Unique email address.")


class CreateBrandRequest(BaseModel):
    """POST /api/brands request body."""

    name: str = Field(..., min_length=1, max_length=120, description="Brand name (unique).")
    description: Optional[str] = Field(None, max_length=500)
