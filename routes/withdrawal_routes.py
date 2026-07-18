"""
routes/withdrawal_routes.py
-----------------------------
Blueprint for withdrawal-related endpoints.
"""

from flask import Blueprint
from controllers.withdrawal_controller import (
    create_withdrawal,
    get_withdrawals,
    get_withdrawal,
    update_withdrawal_status,
)

withdrawal_bp = Blueprint("withdrawals", __name__, url_prefix="/api/withdrawals")

withdrawal_bp.add_url_rule("", "create_withdrawal", create_withdrawal, methods=["POST"])
withdrawal_bp.add_url_rule("", "get_withdrawals", get_withdrawals, methods=["GET"])
withdrawal_bp.add_url_rule("/<string:withdrawal_id>", "get_withdrawal", get_withdrawal, methods=["GET"])
withdrawal_bp.add_url_rule("/<string:withdrawal_id>/status", "update_withdrawal_status", update_withdrawal_status, methods=["PUT"])
