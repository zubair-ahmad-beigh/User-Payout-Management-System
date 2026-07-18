"""
tests/conftest.py
------------------
pytest fixtures for the entire test suite.

Uses an in-memory SQLite database so tests are:
  - Fast (no file I/O)
  - Isolated (fresh DB per test with cleanup)
  - Safe (no production data touched)
"""

from __future__ import annotations

import pytest
from flask import Flask

from app import create_app
from config import TestingConfig
from database import db as _db


@pytest.fixture(scope="session")
def app() -> Flask:
    """Create the Flask app with TestingConfig once per test session."""
    flask_app = create_app(TestingConfig)
    flask_app.config.update({"TESTING": True})
    with flask_app.app_context():
        _db.create_all()
        yield flask_app
        _db.drop_all()


@pytest.fixture(scope="function")
def client(app):
    """Flask test client per test function."""
    return app.test_client()


@pytest.fixture(scope="function", autouse=True)
def db_session(app):
    """
    Per-function DB cleanup for test isolation.
    Deletes all data after each test in a deterministic order.
    """
    with app.app_context():
        yield _db.session
        # Cleanup in reverse FK dependency order
        _db.session.execute(_db.text("DELETE FROM audit_logs"))
        _db.session.execute(_db.text("DELETE FROM adjustment_ledger"))
        _db.session.execute(_db.text("DELETE FROM withdrawals"))
        _db.session.execute(_db.text("DELETE FROM payouts"))
        _db.session.execute(_db.text("DELETE FROM sales"))
        _db.session.execute(_db.text("DELETE FROM users"))
        _db.session.execute(_db.text("DELETE FROM brands"))
        _db.session.commit()


@pytest.fixture
def sample_brand(db_session, app):
    """Create a sample brand for tests."""
    with app.app_context():
        from models.brand import Brand
        brand = Brand(name="TestBrand", description="Test")
        db_session.add(brand)
        db_session.commit()
        db_session.refresh(brand)
        return brand


@pytest.fixture
def sample_user(db_session, app):
    """Create a sample user with zero balance."""
    with app.app_context():
        from models.user import User
        user = User(name="Test User", email="test@example.com")
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user


@pytest.fixture
def sample_user_with_balance(db_session, app):
    """Create a sample user with ₹500 withdrawable balance."""
    with app.app_context():
        from models.user import User
        user = User(name="Rich User", email="rich@example.com", withdrawable_balance=500.0)
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user


@pytest.fixture
def sample_sale(db_session, sample_user, sample_brand, app):
    """Create a pending sale of ₹100."""
    with app.app_context():
        from models.sale import Sale, SaleStatus
        sale = Sale(
            user_id=sample_user.id,
            brand_id=sample_brand.id,
            earning=100.0,
            reference_id="TEST-SALE-001",
            status=SaleStatus.PENDING,
        )
        db_session.add(sale)
        db_session.commit()
        db_session.refresh(sale)
        return sale


@pytest.fixture
def sample_sale_30(db_session, sample_user, sample_brand, app):
    """Create a pending sale of ₹30."""
    with app.app_context():
        from models.sale import Sale, SaleStatus
        sale = Sale(
            user_id=sample_user.id,
            brand_id=sample_brand.id,
            earning=30.0,
            reference_id="TEST-SALE-30",
            status=SaleStatus.PENDING,
        )
        db_session.add(sale)
        db_session.commit()
        db_session.refresh(sale)
        return sale


@pytest.fixture
def sample_sale_50(db_session, sample_user, sample_brand, app):
    """Create a pending sale of ₹50."""
    with app.app_context():
        from models.sale import Sale, SaleStatus
        sale = Sale(
            user_id=sample_user.id,
            brand_id=sample_brand.id,
            earning=50.0,
            reference_id="TEST-SALE-50",
            status=SaleStatus.PENDING,
        )
        db_session.add(sale)
        db_session.commit()
        db_session.refresh(sale)
        return sale
