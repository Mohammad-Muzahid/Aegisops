"""User accounts and roles (PostgreSQL `users`, `roles`, `user_roles`; in memory without a database)."""

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from aegisops.domain.enums import Role
from aegisops.security.passwords import hash_password


@dataclass
class User:
    username: str
    display_name: str
    roles: list[Role]
    password_hash: str | None = field(default=None, repr=False)
    is_active: bool = True


class MemoryUsers:
    def __init__(self) -> None:
        self._users: dict[str, User] = {}

    async def get(self, username: str) -> User | None:
        return self._users.get(username)

    async def all(self) -> list[User]:
        return sorted(self._users.values(), key=lambda u: u.username)

    async def upsert(
        self, username: str, display_name: str, roles: list[Role], password: str | None = None, active: bool = True
    ) -> User:
        current = self._users.get(username)
        hashed = hash_password(password) if password else (current.password_hash if current else None)
        user = User(username, display_name, roles, hashed, active)
        self._users[username] = user
        return user


class PgUsers:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get(self, username: str) -> User | None:
        from aegisops.database.models import UserRow  # noqa: PLC0415

        async with self._sessions() as s:
            row = await s.scalar(
                select(UserRow).where(UserRow.username == username).options(selectinload(UserRow.roles))
            )
            return _user(row) if row else None

    async def all(self) -> list[User]:
        from aegisops.database.models import UserRow  # noqa: PLC0415

        async with self._sessions() as s:
            rows = (
                await s.scalars(select(UserRow).options(selectinload(UserRow.roles)).order_by(UserRow.username))
            ).all()
            return [_user(r) for r in rows]

    async def upsert(
        self, username: str, display_name: str, roles: list[Role], password: str | None = None, active: bool = True
    ) -> User:
        from aegisops.database.models import RoleRow, UserRow  # noqa: PLC0415

        async with self._sessions.begin() as s:
            role_rows = []
            for r in roles:
                row = await s.scalar(select(RoleRow).where(RoleRow.name == r.value))
                if row is None:
                    row = RoleRow(name=r.value)
                    s.add(row)
                role_rows.append(row)
            user = await s.scalar(
                select(UserRow).where(UserRow.username == username).options(selectinload(UserRow.roles))
            )
            if user is None:
                user = UserRow(username=username, display_name=display_name)
                s.add(user)
            user.display_name, user.is_active, user.roles = display_name, active, role_rows
            if password:
                user.password_hash = hash_password(password)
            await s.flush()
            return User(username, display_name, roles, user.password_hash, active)


def _user(row: object) -> User:
    r = row  # UserRow
    return User(r.username, r.display_name, [Role(x.name) for x in r.roles], r.password_hash, r.is_active)  # type: ignore[attr-defined]
