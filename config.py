"""
config.py
---------
Application configuration classes.

Loaded via environment variables with safe defaults for each environment.
Uses the Factory Method pattern: create_app() picks the right config class.
"""

from __future__ import annotations

import os
from dotenv import load_dotenv

load_dotenv()


class BaseConfig:
    """Shared defaults for all environments."""

    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-secret-key-change-in-prod")
    SQLALCHEMY_TRACK_MODIFICATIONS: bool = False
    JSON_SORT_KEYS: bool = False

    # Business rule constants
    ADVANCE_PAYOUT_PERCENT: float = float(os.getenv("ADVANCE_PAYOUT_PERCENT", "10"))
    WITHDRAWAL_COOLDOWN_HOURS: int = int(os.getenv("WITHDRAWAL_COOLDOWN_HOURS", "24"))

    # Pagination
    DEFAULT_PAGE_SIZE: int = 20
    MAX_PAGE_SIZE: int = 100

    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")


class DevelopmentConfig(BaseConfig):
    """Development environment — SQLite, debug ON."""

    DEBUG: bool = True
    SQLALCHEMY_DATABASE_URI: str = os.getenv(
        "DATABASE_URL", "sqlite:///payout_system_dev.db"
    )
    SQLALCHEMY_ECHO: bool = False  # Set True to log SQL queries


class TestingConfig(BaseConfig):
    """Testing environment — in-memory SQLite, no rate limiting."""

    TESTING: bool = True
    DEBUG: bool = True
    SQLALCHEMY_DATABASE_URI: str = "sqlite:///:memory:"
    SQLALCHEMY_ECHO: bool = False
    WTF_CSRF_ENABLED: bool = False
    ADVANCE_PAYOUT_PERCENT: float = 10.0
    WITHDRAWAL_COOLDOWN_HOURS: int = 24


class ProductionConfig(BaseConfig):
    """Production environment — strict settings."""

    DEBUG: bool = False
    SQLALCHEMY_DATABASE_URI: str = os.getenv("DATABASE_URL", "sqlite:///payout_system.db")
    SQLALCHEMY_ECHO: bool = False


# Registry for config selection by name
config_by_name: dict[str, type[BaseConfig]] = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config() -> type[BaseConfig]:
    """Return the active config class based on FLASK_ENV."""
    env = os.getenv("FLASK_ENV", "development")
    return config_by_name.get(env, DevelopmentConfig)
