"""
routes/user_routes.py
----------------------
Blueprint for user and brand endpoints.
"""

from flask import Blueprint
from controllers.user_controller import (
    create_user,
    get_users,
    get_user,
    get_user_balance,
    get_user_ledger,
    create_brand,
    get_brands,
)

user_bp = Blueprint("users", __name__, url_prefix="/api")

# User endpoints
user_bp.add_url_rule("/users", "create_user", create_user, methods=["POST"])
user_bp.add_url_rule("/users", "get_users", get_users, methods=["GET"])
user_bp.add_url_rule("/users/<string:user_id>", "get_user", get_user, methods=["GET"])
user_bp.add_url_rule("/users/<string:user_id>/balance", "get_user_balance", get_user_balance, methods=["GET"])
user_bp.add_url_rule("/users/<string:user_id>/ledger", "get_user_ledger", get_user_ledger, methods=["GET"])

# Brand endpoints
user_bp.add_url_rule("/brands", "create_brand", create_brand, methods=["POST"])
user_bp.add_url_rule("/brands", "get_brands", get_brands, methods=["GET"])
