import logging
import os
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from fastapi_users import BaseUserManager, FastAPIUsers, UUIDIDMixin, models
from fastapi_users.authentication import (
    AuthenticationBackend,
    CookieTransport,
    JWTStrategy,
)
from fastapi_users.exceptions import InvalidPasswordException
from sqlalchemy.exc import IntegrityError

from backend.services.authentication.dbs import (
    USERNAME_INDEX_NAME,
    AccountDatabase,
    User,
    get_user_db,
)
from backend.services.authentication.schema import UserCreate, UserUpdate

logger = logging.getLogger(__name__)

# The secret that signs every login cookie and every reset/verify token.
#
# It used to be the literal string "SECRET". That is not a weak key, it is a
# published one: this repository is public, so anyone could mint a cookie for
# any account. The value now comes from the environment, and the app refuses to
# start without it unless it is explicitly running in development.
#
#     python -c "import secrets; print(secrets.token_urlsafe(48))"
#
# Rotating this signs everyone out, which is the intended cost of a leak.
_is_development = os.getenv("ENVIRONMENT", "").strip().lower() == "development"
_configured_secret = os.getenv("AUTH_SECRET")

if _configured_secret is None:
    if not _is_development:
        raise RuntimeError(
            "AUTH_SECRET is not set. Generate one with "
            '`python -c "import secrets; print(secrets.token_urlsafe(48))"` '
            "and add it to the environment before starting in production."
        )
    # Kept only so a fresh clone runs without setup. Never used in production,
    # because the branch above raises first.
    SECRET = "development-only-secret"
    logger.warning(
        "AUTH_SECRET is not set; using a development-only secret. "
        "Set AUTH_SECRET before deploying."
    )
else:
    if not _configured_secret.strip():
        raise RuntimeError("AUTH_SECRET must not be empty or whitespace-only.")
    if len(_configured_secret.strip().encode("utf-8")) < 32:
        raise RuntimeError(
            "AUTH_SECRET must be at least 32 bytes. Generate one with "
            '`python -c "import secrets; print(secrets.token_urlsafe(48))"`.'
        )
    SECRET = _configured_secret


class UserManager(UUIDIDMixin, BaseUserManager[User, uuid.UUID]):
    user_db: AccountDatabase
    reset_password_token_secret = SECRET
    verification_token_secret = SECRET

    async def authenticate(self, credentials: OAuth2PasswordRequestForm) -> User | None:
        identifier = credentials.username.strip()
        if "@" in identifier:
            credentials.username = identifier
            return await super().authenticate(credentials)

        user = await self.user_db.get_by_username(identifier)
        if user is None:
            # Match the email login path's work for an unknown account.
            self.password_helper.hash(credentials.password)
            return None

        verified, upgraded_hash = self.password_helper.verify_and_update(
            credentials.password, user.hashed_password
        )
        if not verified:
            return None
        if upgraded_hash is not None:
            await self.user_db.update(user, {"hashed_password": upgraded_hash})
        return user

    @asynccontextmanager
    async def _handle_username_conflict(self):
        try:
            yield
        except IntegrityError as error:
            if (
                getattr(error.orig.__cause__, "constraint_name", None)
                != USERNAME_INDEX_NAME
            ):
                raise
            await self.user_db.session.rollback()
            raise HTTPException(
                status_code=409, detail="That username is already taken."
            ) from error

    async def create(
        self,
        user_create: UserCreate,
        safe: bool = False,
        request: Request | None = None,
    ) -> User:
        async with self._handle_username_conflict():
            return await super().create(user_create, safe=safe, request=request)

    async def update(
        self,
        user_update: UserUpdate,
        user: User,
        safe: bool = False,
        request: Request | None = None,
    ) -> User:
        async with self._handle_username_conflict():
            return await super().update(user_update, user, safe=safe, request=request)

    async def validate_password(self, password: str, user) -> None:
        if len(password) < 8:
            raise InvalidPasswordException(
                reason="Password must be at least 8 characters long."
            )

    async def on_after_register(self, user: User, request: Request | None = None):
        logger.info("User %s has registered.", user.id)

    # Password reset and verification have no delivery mechanism yet. Their
    # routes were removed rather than left printing secrets to the server log,
    # so there is nothing to implement here until an email sender exists.


async def get_user_manager(user_db: AccountDatabase = Depends(get_user_db)):  # noqa: B008
    """
    Provide a UserManager instance for dependency injection.

    Parameters:
        user_db (SQLAlchemyUserDatabase): The SQLAlchemy-backed user database used to
        construct the manager.

    Returns:
        user_manager (UserManager): A UserManager instance initialized with the given
        user_db, yielded for use as a FastAPI dependency.
    """
    yield UserManager(user_db)


cookie_transport = CookieTransport(
    cookie_max_age=3600,
    cookie_secure=not _is_development,
    cookie_samesite="lax" if _is_development else "none",
)


def get_jwt_strategy() -> JWTStrategy[models.UP, models.ID]:
    """
    Create a JWT strategy configured with the module SECRET
    and a 3600-second token lifetime.

    Returns:
        JWTStrategy[models.UP, models.ID]: JWT strategy instance that signs tokens with
        SECRET and sets tokens to expire after 3600 seconds.
    """
    return JWTStrategy(secret=SECRET, lifetime_seconds=3600)


auth_backend = AuthenticationBackend(
    name="jwt",
    transport=cookie_transport,
    get_strategy=get_jwt_strategy,
)

fastapi_users = FastAPIUsers[User, uuid.UUID](get_user_manager, [auth_backend])

current_active_user = fastapi_users.current_user(active=True)
optional_active_user = fastapi_users.current_user(active=True, optional=True)
