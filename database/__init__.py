"""
database/__init__.py
--------------------
Central SQLAlchemy db instance.

Imported by every model and the Flask app factory.
Using a single shared instance avoids circular imports.
"""

from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate

db: SQLAlchemy = SQLAlchemy()
migrate: Migrate = Migrate()


def init_db(app) -> None:
    """Bind db and migrate to the Flask application instance."""
    db.init_app(app)
    migrate.init_app(app, db)
