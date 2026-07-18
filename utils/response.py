"""
utils/response.py
-----------------
Standardised JSON response helpers.

All API endpoints return a consistent envelope:
  {
    "success": true | false,
    "data":    <payload> | null,
    "error":   null | { "code": "...", "message": "...", "details": {} },
    "meta":    { "timestamp": "...", "version": "1.0" }
  }

Using helpers instead of ad-hoc jsonify() calls ensures:
  - Consistent response shape across all endpoints.
  - Single place to change the envelope format.
  - Easier client-side parsing.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from flask import jsonify


_API_VERSION = "1.0"


def _meta() -> dict:
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": _API_VERSION,
    }


def success_response(
    data: Any = None,
    message: str | None = None,
    status_code: int = 200,
    meta_extra: dict | None = None,
) -> tuple:
    """Return a successful JSON response."""
    meta = _meta()
    if meta_extra:
        meta.update(meta_extra)
    payload = {
        "success": True,
        "data": data,
        "error": None,
        "meta": meta,
    }
    if message:
        payload["message"] = message
    return jsonify(payload), status_code


def error_response(
    message: str,
    error_code: str = "ERROR",
    status_code: int = 400,
    details: dict | None = None,
) -> tuple:
    """Return an error JSON response."""
    payload = {
        "success": False,
        "data": None,
        "error": {
            "code": error_code,
            "message": message,
            "details": details or {},
        },
        "meta": _meta(),
    }
    return jsonify(payload), status_code


def paginated_response(
    items: list,
    total: int,
    page: int,
    page_size: int,
    status_code: int = 200,
) -> tuple:
    """Return a paginated JSON response."""
    meta = _meta()
    meta.update(
        {
            "pagination": {
                "total": total,
                "page": page,
                "page_size": page_size,
                "total_pages": (total + page_size - 1) // page_size if page_size else 1,
                "has_next": (page * page_size) < total,
                "has_prev": page > 1,
            }
        }
    )
    payload = {
        "success": True,
        "data": items,
        "error": None,
        "meta": meta,
    }
    return jsonify(payload), status_code
