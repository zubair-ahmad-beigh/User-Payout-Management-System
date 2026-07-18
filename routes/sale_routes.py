"""
routes/sale_routes.py
----------------------
Blueprint for sale-related endpoints.
"""

from flask import Blueprint
from controllers.sale_controller import create_sale, get_sales, get_sale, update_sale_status

sale_bp = Blueprint("sales", __name__, url_prefix="/api/sales")

sale_bp.add_url_rule("", "create_sale", create_sale, methods=["POST"])
sale_bp.add_url_rule("", "get_sales", get_sales, methods=["GET"])
sale_bp.add_url_rule("/<string:sale_id>", "get_sale", get_sale, methods=["GET"])
sale_bp.add_url_rule("/<string:sale_id>/status", "update_sale_status", update_sale_status, methods=["PUT"])
