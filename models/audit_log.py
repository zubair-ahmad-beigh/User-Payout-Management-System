"""
models/audit_log.py
-------------------
AuditLog — append-only event log for all system state changes.

Why this table exists:
  Regulatory and operational requirement. Every state transition in the
  system (sale status change, payout created, withdrawal approved etc.)
  writes an immutable audit entry. This provides a complete trail for
  investigation, compliance, and debugging without touching production records.

Design:
  Records are NEVER updated or deleted. The table has no updated_at column.
  actor_id is nullable because system-initiated events (batch jobs) have no
  human actor.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import String, DateTime, Text, ForeignKey, Index, JSON
from sqlalchemy.orm import Mapped, mapped_column

from database import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AuditLog(db.Model):
    """
    Immutable audit event.

    Attributes:
        id          : UUID primary key.
        entity_type : The table/entity name (e.g. "sale", "payout").
        entity_id   : The UUID of the affected record.
        action      : Short action descriptor (e.g. "STATUS_CHANGED", "CREATED").
        actor_id    : FK to User who performed the action (null for system).
        actor_type  : "user" | "admin" | "system".
        old_value   : JSON snapshot of before state (nullable).
        new_value   : JSON snapshot of after state (nullable).
        description : Human-readable event summary.
        ip_address  : Requesting IP address (for human actions).
        created_at  : Event timestamp (immutable).
    """

    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_type: Mapped[str] = mapped_column(String(20), default="system", nullable=False)
    old_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    new_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )

    __table_args__ = (
        Index("ix_audit_entity", "entity_type", "entity_id"),
        Index("ix_audit_actor", "actor_id", "created_at"),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<AuditLog id={self.id} entity={self.entity_type}/{self.entity_id} "
            f"action={self.action}>"
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "entity_type": self.entity_type,
            "entity_id": self.entity_id,
            "action": self.action,
            "actor_id": self.actor_id,
            "actor_type": self.actor_type,
            "old_value": self.old_value,
            "new_value": self.new_value,
            "description": self.description,
            "ip_address": self.ip_address,
            "created_at": self.created_at.isoformat(),
        }
