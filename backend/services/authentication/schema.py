import uuid
from typing import Annotated

from fastapi_users import schemas
from pydantic import BeforeValidator, StringConstraints, field_validator


def normalize_username(value: object) -> object:
    return value.strip().lower() if isinstance(value, str) else value


Username = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{2,31}$"),
    BeforeValidator(normalize_username),
]


class UserRead(schemas.BaseUser[uuid.UUID]):
    username: str | None


class UserCreate(schemas.BaseUserCreate):
    username: Username | None = None


class UserUpdate(schemas.BaseUserUpdate):
    username: Username | None = None

    @field_validator("username")
    @classmethod
    def check_username(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Choose a username.")
        return value
