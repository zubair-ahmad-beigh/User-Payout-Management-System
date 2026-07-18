"""
app.py
------
Flask application factory and entry point.

Usage:
    python app.py                     # Development server
    FLASK_ENV=production python app.py

The create_app() factory pattern allows the app to be instantiated with
different configs (development, testing, production) enabling clean testing.
"""

from __future__ import annotations

import os
from flask import Flask, jsonify

from config import get_config
from database import init_db, db
from utils.logger import configure_logging, get_logger
from utils.response import success_response, error_response
from utils.exceptions import PayoutSystemError

log = get_logger(__name__)


def create_app(config_class=None) -> Flask:
    """
    Flask application factory.

    Args:
        config_class: Config class to use. Defaults to environment-based selection.

    Returns:
        Configured Flask app instance.
    """
    app = Flask(__name__)

    # ── Configuration ─────────────────────────────────────────────────────────
    cfg = config_class or get_config()
    app.config.from_object(cfg)

    # ── Logging ───────────────────────────────────────────────────────────────
    configure_logging(app.config.get("LOG_LEVEL", "INFO"))

    # ── Database ──────────────────────────────────────────────────────────────
    init_db(app)

    with app.app_context():
        # Import all models so SQLAlchemy knows about them
        import models  # noqa: F401
        db.create_all()
        log.info("database.initialized")

    # ── Swagger / Flasgger ────────────────────────────────────────────────────
    _register_swagger(app)

    # ── Blueprints ────────────────────────────────────────────────────────────
    _register_blueprints(app)

    # ── Health check ──────────────────────────────────────────────────────────
    @app.route("/health", methods=["GET"])
    def health_check():
        """
        GET /health
        Health check endpoint for load balancers and monitoring.
        ---
        tags:
          - Health
        responses:
          200:
            description: Service is healthy.
            content:
              application/json:
                example:
                  status: healthy
                  database: connected
                  version: "1.0"
        """
        try:
            db.session.execute(db.text("SELECT 1"))
            db_status = "connected"
        except Exception:
            db_status = "disconnected"

        return jsonify({
            "status": "healthy" if db_status == "connected" else "degraded",
            "database": db_status,
            "version": "1.0",
            "environment": os.getenv("FLASK_ENV", "development"),
        }), 200

    # ── Global error handlers ─────────────────────────────────────────────────
    _register_error_handlers(app)

    log.info("app.started", env=os.getenv("FLASK_ENV", "development"))
    return app


def _register_blueprints(app: Flask) -> None:
    """Register all route blueprints."""
    from routes.sale_routes import sale_bp
    from routes.payout_routes import payout_bp
    from routes.withdrawal_routes import withdrawal_bp
    from routes.user_routes import user_bp
    from routes.audit_routes import audit_bp

    app.register_blueprint(sale_bp)
    app.register_blueprint(payout_bp)
    app.register_blueprint(withdrawal_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(audit_bp)


def _register_swagger(app: Flask) -> None:
    """Configure Flasgger for Swagger UI."""
    try:
        from flasgger import Swagger
        swagger_config = {
            "headers": [],
            "specs": [
                {
                    "endpoint": "apispec",
                    "route": "/apispec.json",
                    "rule_filter": lambda rule: True,
                    "model_filter": lambda tag: True,
                }
            ],
            "static_url_path": "/flasgger_static",
            "swagger_ui": True,
            "specs_route": "/docs/",
        }
        template = {
            "info": {
                "title": "User Payout Management System",
                "description": (
                    "A production-quality backend API for managing affiliate user payouts.\n\n"
                    "## Features\n"
                    "- **Advance Payouts**: 10% advance on all pending sales (idempotent batch job)\n"
                    "- **Reconciliation**: Admin approval/rejection with carry-forward adjustments\n"
                    "- **Withdrawals**: 24-hour cooldown, balance validation, failure recovery\n"
                    "- **Audit Logs**: Immutable event trail for all operations\n"
                ),
                "version": "1.0.0",
                "contact": {"email": "admin@payoutsystem.com"},
            },
            "host": "localhost:5000",
            "basePath": "/",
            "schemes": ["http", "https"],
            "tags": [
                {"name": "Health", "description": "Service health check"},
                {"name": "Users", "description": "User management"},
                {"name": "Brands", "description": "Brand management"},
                {"name": "Sales", "description": "Sale lifecycle management"},
                {"name": "Payouts", "description": "Advance and final payouts"},
                {"name": "Withdrawals", "description": "User withdrawal management"},
                {"name": "Audit", "description": "Audit log queries"},
            ],
        }
        Swagger(app, config=swagger_config, template=template)
        log.info("swagger.registered", url="/docs/")
    except ImportError:
        log.warning("swagger.skipped", reason="flasgger not installed")


def _register_error_handlers(app: Flask) -> None:
    """Register global exception → HTTP response mappings."""

    @app.errorhandler(PayoutSystemError)
    def handle_domain_error(exc: PayoutSystemError):
        log.warning(
            "domain_error",
            error_code=exc.error_code,
            message=exc.message,
            details=exc.details,
        )
        return error_response(exc.message, exc.error_code, exc.http_status, exc.details)

    @app.errorhandler(404)
    def handle_404(exc):
        return error_response("The requested resource was not found.", "NOT_FOUND", 404)

    @app.errorhandler(405)
    def handle_405(exc):
        return error_response("Method not allowed.", "METHOD_NOT_ALLOWED", 405)

    @app.errorhandler(500)
    def handle_500(exc):
        log.error("unhandled_server_error", error=str(exc), exc_info=True)
        return error_response("Internal server error.", "INTERNAL_ERROR", 500)


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    flask_app = create_app()
    port = int(os.getenv("PORT", 5000))
    debug = os.getenv("FLASK_ENV", "development") == "development"
    log.info("server.starting", port=port, debug=debug)
    flask_app.run(host="0.0.0.0", port=port, debug=debug)
