"""
repositories/audit_log_repository.py
---------------------------------------
Data access layer for AuditLog entities.

AuditLog is append-only — no update or delete methods are exposed.
"""

from __future__ import annotations

from sqlalchemy.orm import Session
from sqlalchemy import select, and_

from database import db
from models.audit_log import AuditLog


class AuditLogRepository:
    """Write and query audit log entries."""

    def __init__(self, session: Session | None = None) -> None:
        self._session = session or db.session

    def append(
        self,
        entity_type: str,
        entity_id: str,
        action: str,
        actor_id: str | None = None,
        actor_type: str = "system",
        old_value: dict | None = None,
        new_value: dict | None = None,
        description: str | None = None,
        ip_address: str | None = None,
    ) -> AuditLog:
        """Create an immutable audit event and flush to the session."""
        entry = AuditLog(
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            actor_id=actor_id,
            actor_type=actor_type,
            old_value=old_value,
            new_value=new_value,
            description=description,
            ip_address=ip_address,
        )
        self._session.add(entry)
        self._session.flush()
        return entry

    def get_by_entity(
        self,
        entity_type: str,
        entity_id: str,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[AuditLog], int]:
        filters = [
            AuditLog.entity_type == entity_type,
            AuditLog.entity_id == entity_id,
        ]
        total = self._session.execute(
            select(db.func.count())
            .select_from(AuditLog)
            .where(and_(*filters))
        ).scalar_one()
        items = self._session.execute(
            select(AuditLog)
            .where(and_(*filters))
            .order_by(AuditLog.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).scalars().all()
        return list(items), total

    def list_all(
        self,
        entity_type: str | None = None,
        action: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[AuditLog], int]:
        filters = []
        if entity_type:
            filters.append(AuditLog.entity_type == entity_type)
        if action:
            filters.append(AuditLog.action == action)
        where = and_(*filters) if filters else True
        total = self._session.execute(
            select(db.func.count()).select_from(AuditLog).where(where)
        ).scalar_one()
        items = self._session.execute(
            select(AuditLog)
            .where(where)
            .order_by(AuditLog.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).scalars().all()
        return list(items), total
