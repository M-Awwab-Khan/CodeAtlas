"""User model for the bench app."""

from dataclasses import dataclass, field


@dataclass
class User:
    email: str
    password_hash: str
    display_name: str = ""
    roles: list[str] = field(default_factory=list)
    created_at: float = 0.0

    def is_admin(self) -> bool:
        return "admin" in self.roles


class UserStore:
    """In-memory user registry with duplicate-email protection."""

    def __init__(self) -> None:
        self._users: dict[str, User] = {}

    def add(self, user: User) -> User:
        if user.email in self._users:
            raise ValueError(f"duplicate user {user.email}")
        self._users[user.email] = user
        return user

    def get(self, email: str) -> User | None:
        return self._users.get(email)

    def admins(self) -> list[User]:
        return [u for u in self._users.values() if u.is_admin()]
