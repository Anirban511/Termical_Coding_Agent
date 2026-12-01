from dataclasses import dataclass

from app.validators import validate_email


@dataclass
class User:
    email: str

    def __post_init__(self) -> None:
        validate_email(self.email)
