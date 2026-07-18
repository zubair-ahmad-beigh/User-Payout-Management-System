"""
repositories/brand_repository.py
----------------------------------
Data access layer for Brand entities.
"""

from __future__ import annotations

from sqlalchemy.orm import Session
from sqlalchemy import select

from database import db
from models.brand import Brand
from utils.exceptions import NotFoundError, ConflictError


class BrandRepository:
    """CRUD operations for Brand."""

    def __init__(self, session: Session | None = None) -> None:
        self._session = session or db.session

    def get_by_id(self, brand_id: str) -> Brand:
        brand = self._session.get(Brand, brand_id)
        if not brand:
            raise NotFoundError(f"Brand '{brand_id}' not found.")
        return brand

    def get_by_name(self, name: str) -> Brand | None:
        return self._session.execute(
            select(Brand).where(Brand.name == name)
        ).scalar_one_or_none()

    def list_all(self, page: int = 1, page_size: int = 20) -> tuple[list[Brand], int]:
        total = self._session.execute(
            select(db.func.count()).select_from(Brand)
        ).scalar_one()
        items = self._session.execute(
            select(Brand)
            .order_by(Brand.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).scalars().all()
        return list(items), total

    def create(self, name: str, description: str | None = None) -> Brand:
        existing = self.get_by_name(name)
        if existing:
            raise ConflictError(f"Brand with name '{name}' already exists.")
        brand = Brand(name=name, description=description)
        self._session.add(brand)
        self._session.flush()
        return brand
