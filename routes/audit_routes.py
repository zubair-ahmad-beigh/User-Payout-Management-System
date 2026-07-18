"""
routes/audit_routes.py
-----------------------
Blueprint for audit log endpoints.
"""

from flask import Blueprint
from controllers.audit_controller import get_audit_logs, get_entity_audit_log

audit_bp = Blueprint("audit", __name__, url_prefix="/api/audit")

audit_bp.add_url_rule("", "get_audit_logs", get_audit_logs, methods=["GET"])
audit_bp.add_url_rule(
    "/<string:entity_type>/<string:entity_id>",
    "get_entity_audit_log",
    get_entity_audit_log,
    methods=["GET"],
)
