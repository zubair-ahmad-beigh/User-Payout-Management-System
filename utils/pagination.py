"""
utils/pagination.py
-------------------
Offset-based pagination helper.

Extracted so that all list endpoints use the same query-string conventions:
  ?page=1&page_size=20
"""

from __future__ import annotations

from flask import request

from config import BaseConfig


def get_pagination_params() -> tuple[int, int]:
    """
    Parse and validate ?page and ?page_size query params.

    Returns:
        (page, page_size) — both >= 1; page_size capped at MAX_PAGE_SIZE.
    """
    try:
        page = max(1, int(request.args.get("page", 1)))
    except (ValueError, TypeError):
        page = 1

    try:
        page_size = min(
            max(1, int(request.args.get("page_size", BaseConfig.DEFAULT_PAGE_SIZE))),
            BaseConfig.MAX_PAGE_SIZE,
        )
    except (ValueError, TypeError):
        page_size = BaseConfig.DEFAULT_PAGE_SIZE

    return page, page_size


def paginate_query(query, page: int, page_size: int):
    """
    Apply LIMIT / OFFSET to a SQLAlchemy query.

    Returns:
        (items, total_count)
    """
    total: int = query.count()
    items = query.offset((page - 1) * page_size).limit(page_size).all()
    return items, total
