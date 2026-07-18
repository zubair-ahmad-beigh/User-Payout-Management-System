"""
routes/payout_routes.py
------------------------
Blueprint for payout-related endpoints.
"""

from flask import Blueprint
from controllers.payout_controller import (
    run_advance_payout,
    get_payouts,
    get_payout,
    update_payout_status,
)

payout_bp = Blueprint("payouts", __name__, url_prefix="/api/payouts")

payout_bp.add_url_rule("/advance", "run_advance_payout", run_advance_payout, methods=["POST"])
payout_bp.add_url_rule("", "get_payouts", get_payouts, methods=["GET"])
payout_bp.add_url_rule("/<string:payout_id>", "get_payout", get_payout, methods=["GET"])
payout_bp.add_url_rule("/<string:payout_id>/status", "update_payout_status", update_payout_status, methods=["PUT"])
