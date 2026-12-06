import uuid
from collections.abc import AsyncGenerator
from datetime import datetime

from dotenv import load_dotenv
from fastapi import Depends
from fastapi_users_db_sqlalchemy import (
    SQLAlchemyBaseUserTableUUID,
    SQLAlchemyUserDatabase,
)
from sqlalchemy import DateTime, ForeignKey, String, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from backend.services.authentication.config import account_database_config

load_dotenv()

account_db = account_database_config()


class Base(DeclarativeBase):
    pass


class User(SQLAlchemyBaseUserTableUUID, Base):
    username: Mapped[str | None] = mapped_column(String(32))


USERNAME_INDEX_NAME = "uq_user_username"


class AccountDatabase(SQLAlchemyUserDatabase[User, uuid.UUID]):
    async def get_by_username(self, username: str) -> User | None:
        result = await self.session.execute(
            select(User).where(func.lower(User.username) == username.lower())
        )
        return result.scalar_one_or_none()


class SavedPost(Base):
    """
    A user's bookmark, stored in the same database as the users.

    The post itself lives in Supabase (a different database), so `post_id` is a
    bare UUID with no foreign key: a cross-database constraint is not possible,
    and enforcing existence would need the backend to hold a Supabase service
    key just to validate an id. The frontend already reads posts from Supabase
    with the publishable key, so a stale id simply drops out of the saved list
    when the rows are matched.

    The composite primary key does the important work: saving the same post
    twice is a no-op instead of a duplicate row, without a lookup first.
    """

    __tablename__ = "saved_posts"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user.id", ondelete="CASCADE"),
        primary_key=True,
    )
    post_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class LikedPost(Base):
    __tablename__ = "liked_posts"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="CASCADE"), primary_key=True
    )
    post_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, index=True
    )


engine = create_async_engine(
    account_db.url,
    connect_args=account_db.connect_args,
)
async_session_maker = async_sessionmaker(engine, expire_on_commit=False)


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_maker() as session:
        yield session


async def get_user_db(session: AsyncSession = Depends(get_async_session)):  # noqa: B008
    yield AccountDatabase(session, User)
