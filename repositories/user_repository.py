"""
repositories/user_repository.py
---------------------------------
Data access layer for User entities.

All database I/O for users lives here. Services call these methods;
they never touch db.session directly.

Key design decisions:
  - get_by_id_for_update() uses SELECT FOR UPDATE (pessimistic lock) to
    prevent concurrent balance mutations. SQLite doesn't support true
    row-level locks so we rely on SQLite's deferred transaction + the
    version_id optimistic check as a fallback.
  - All writes use db.session but do NOT commit — the service layer owns
    the transaction boundary.
"""

from __future__ import annotations

from sqlalchemy.orm import Session
from sqlalchemy import select

from database import db
from models.user import User
from utils.exceptions import NotFoundError, ConcurrencyError


class UserRepository:
    """CRUD + balance operations for User."""

    def __init__(self, session: Session | None = None) -> None:
        self._session = session or db.session

    # ── Queries ───────────────────────────────────────────────────────────────

    def get_by_id(self, user_id: str) -> User:
        """Fetch user by PK. Raises NotFoundError if missing."""
        user = self._session.get(User, user_id)
        if not user:
            raise NotFoundError(f"User '{user_id}' not found.")
        return user

    def get_by_id_for_update(self, user_id: str) -> User:
        """
        Fetch user with a write lock (pessimistic concurrency).

        SQLite serialises writers at the connection level, so this behaves
        correctly. On PostgreSQL this would become SELECT ... FOR UPDATE.
        """
        stmt = (
            select(User)
            .where(User.id == user_id)
            .with_for_update()
        )
        user = self._session.execute(stmt).scalar_one_or_none()
        if not user:
            raise NotFoundError(f"User '{user_id}' not found.")
        return user

    def get_by_email(self, email: str) -> User | None:
        """Fetch user by email. Returns None if not found."""
        return self._session.execute(
            select(User).where(User.email == email)
        ).scalar_one_or_none()

    def list_all(self, page: int = 1, page_size: int = 20) -> tuple[list[User], int]:
        """Return paginated list of users."""
        base = select(User).order_by(User.created_at.desc())
        total = self._session.execute(
            select(db.func.count()).select_from(User)
        ).scalar_one()
        users = self._session.execute(
            base.offset((page - 1) * page_size).limit(page_size)
        ).scalars().all()
        return list(users), total

    # ── Mutations ─────────────────────────────────────────────────────────────

    def create(self, name: str, email: str) -> User:
        """Create and flush (but not commit) a new user."""
        user = User(name=name, email=email)
        self._session.add(user)
        self._session.flush()
        return user

    def credit_balance(self, user_id: str, amount: float) -> User:
        """
        Add `amount` to withdrawable_balance.

        Acquires write lock first. Increments version_id for optimistic check.
        """
        user = self.get_by_id_for_update(user_id)
        user.withdrawable_balance = round(user.withdrawable_balance + amount, 2)
        user.version_id += 1
        self._session.flush()
        return user

    def debit_balance(self, user_id: str, amount: float) -> User:
        """
        Subtract `amount` from withdrawable_balance.

        The service layer must ensure balance >= amount before calling this.
        """
        user = self.get_by_id_for_update(user_id)
        user.withdrawable_balance = round(user.withdrawable_balance - amount, 2)
        user.version_id += 1
        self._session.flush()
        return user

    def apply_carry_forward(self, user_id: str, adjustment: float) -> User:
        """
        Update carry_forward_adjustment by `adjustment` (negative = debit).
        """
        user = self.get_by_id_for_update(user_id)
        user.carry_forward_adjustment = round(
            user.carry_forward_adjustment + adjustment, 2
        )
        user.version_id += 1
        self._session.flush()
        return user

    def update_last_withdrawal(self, user_id: str, timestamp) -> User:
        """Stamp the user's last_withdrawal_at for 24h gate."""
        user = self.get_by_id_for_update(user_id)
        user.last_withdrawal_at = timestamp
        self._session.flush()
        return user

    def save(self, user: User) -> User:
        """Flush a dirty user object."""
        self._session.add(user)
        self._session.flush()
        return user
