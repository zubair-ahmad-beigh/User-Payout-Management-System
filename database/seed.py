"""
database/seed.py
----------------
Seed script — populates the database with sample data for development and demos.

Usage:
    python database/seed.py

Creates:
  - 3 Brands
  - 5 Users
  - 10 Pending Sales (various amounts)
"""

from __future__ import annotations

import sys
import os

# Allow running from project root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from database import db
from models.brand import Brand
from models.user import User
from models.sale import Sale, SaleStatus
from utils.logger import get_logger

log = get_logger(__name__)


BRANDS = [
    {"name": "TechCorp", "description": "Leading technology products brand"},
    {"name": "FashionHub", "description": "Trendy fashion and apparel"},
    {"name": "HomeDecor", "description": "Premium home decor products"},
]

USERS = [
    {"name": "Alice Smith", "email": "alice@example.com"},
    {"name": "Bob Johnson", "email": "bob@example.com"},
    {"name": "Carol White", "email": "carol@example.com"},
    {"name": "David Brown", "email": "david@example.com"},
    {"name": "Eve Martinez", "email": "eve@example.com"},
]


def seed_database() -> None:
    """Seed database with sample data. Idempotent — skips existing records."""
    app = create_app()

    with app.app_context():
        log.info("seed.starting")

        # ── Brands ─────────────────────────────────────────────────────────
        created_brands: list[Brand] = []
        for brand_data in BRANDS:
            existing = db.session.execute(
                db.select(Brand).where(Brand.name == brand_data["name"])
            ).scalar_one_or_none()

            if existing:
                log.info("seed.brand_exists", name=brand_data["name"])
                created_brands.append(existing)
            else:
                brand = Brand(**brand_data)
                db.session.add(brand)
                db.session.flush()
                created_brands.append(brand)
                log.info("seed.brand_created", name=brand.name, id=brand.id)

        # ── Users ──────────────────────────────────────────────────────────
        created_users: list[User] = []
        for user_data in USERS:
            existing = db.session.execute(
                db.select(User).where(User.email == user_data["email"])
            ).scalar_one_or_none()

            if existing:
                log.info("seed.user_exists", email=user_data["email"])
                created_users.append(existing)
            else:
                user = User(**user_data)
                db.session.add(user)
                db.session.flush()
                created_users.append(user)
                log.info("seed.user_created", name=user.name, id=user.id)

        # ── Sales ──────────────────────────────────────────────────────────
        sales_data = [
            (created_users[0], created_brands[0], 30.00,  "ORD-001"),
            (created_users[0], created_brands[1], 50.00,  "ORD-002"),
            (created_users[1], created_brands[0], 100.00, "ORD-003"),
            (created_users[1], created_brands[2], 75.50,  "ORD-004"),
            (created_users[2], created_brands[1], 200.00, "ORD-005"),
            (created_users[2], created_brands[0], 45.00,  "ORD-006"),
            (created_users[3], created_brands[2], 60.00,  "ORD-007"),
            (created_users[3], created_brands[1], 120.00, "ORD-008"),
            (created_users[4], created_brands[0], 90.00,  "ORD-009"),
            (created_users[4], created_brands[2], 150.00, "ORD-010"),
        ]

        for user, brand, earning, ref in sales_data:
            existing = db.session.execute(
                db.select(Sale).where(Sale.reference_id == ref)
            ).scalar_one_or_none()

            if existing:
                log.info("seed.sale_exists", reference_id=ref)
            else:
                sale = Sale(
                    user_id=user.id,
                    brand_id=brand.id,
                    earning=earning,
                    reference_id=ref,
                    status=SaleStatus.PENDING,
                )
                db.session.add(sale)
                log.info("seed.sale_created", reference_id=ref, earning=earning)

        db.session.commit()
        log.info("seed.complete")

        # Print summary
        print("\n" + "=" * 60)
        print("DATABASE SEED COMPLETE")
        print("=" * 60)
        for user in created_users:
            print(f"  User: {user.name} | ID: {user.id} | Email: {user.email}")
        print()
        for brand in created_brands:
            print(f"  Brand: {brand.name} | ID: {brand.id}")
        print("=" * 60 + "\n")


if __name__ == "__main__":
    seed_database()
