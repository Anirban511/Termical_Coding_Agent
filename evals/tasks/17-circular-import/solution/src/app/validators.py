from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.models import User


def validate_email(email: str) -> None:
    """Raise ValueError unless email looks like name@domain.tld."""
    name, _, domain = email.partition("@")
    if not name or "." not in domain:
        raise ValueError(f"invalid email: {email!r}")


def describe(user: User) -> str:
    return f"User <{user.email}>"
