"""Public article counts and the current reader's like."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from httpx import HTTPError
from postgrest.exceptions import APIError
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.services.authentication.dbs import LikedPost, User, get_async_session
from backend.services.authentication.users import (
    current_active_user,
    optional_active_user,
)

router = APIRouter(prefix="/likes", tags=["likes"])


class LikeState(BaseModel):
    count: int
    liked: bool


async def _like_state(
    session: AsyncSession, post_id: uuid.UUID, user_id: uuid.UUID | None
) -> LikeState:
    result = await session.execute(
        select(
            func.count(LikedPost.post_id),
            func.count().filter(LikedPost.user_id == user_id),
        ).where(LikedPost.post_id == post_id)
    )
    count, own_likes = result.one()
    return LikeState(count=count, liked=bool(own_likes))


def _require_public_post(post_id: uuid.UUID) -> None:
    try:
        # The account API can start even when the article service is unavailable.
        from backend.db.repository.posts_repo import is_public_post

        exists = is_public_post(str(post_id))
    except (APIError, HTTPError, ValueError) as error:
        raise HTTPException(
            503, "Could not verify the article. Try again shortly."
        ) from error
    if not exists:
        raise HTTPException(404, "Article not found.")


@router.get("/{post_id}")
async def get_likes(
    post_id: uuid.UUID,
    response: Response,
    user: User | None = Depends(optional_active_user),  # noqa: B008
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> LikeState:
    response.headers["Cache-Control"] = "private, no-store"
    return await _like_state(session, post_id, user.id if user else None)


@router.put("/{post_id}")
async def like_post(
    post_id: uuid.UUID,
    user: User = Depends(current_active_user),  # noqa: B008
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> LikeState:
    await run_in_threadpool(_require_public_post, post_id)
    user_id = user.id
    await session.execute(
        insert(LikedPost)
        .values(user_id=user_id, post_id=post_id)
        .on_conflict_do_nothing()
    )
    await session.commit()
    return await _like_state(session, post_id, user_id)


@router.delete("/{post_id}")
async def unlike_post(
    post_id: uuid.UUID,
    user: User = Depends(current_active_user),  # noqa: B008
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> LikeState:
    user_id = user.id
    await session.execute(
        delete(LikedPost).where(
            LikedPost.user_id == user_id, LikedPost.post_id == post_id
        )
    )
    await session.commit()
    return await _like_state(session, post_id, user_id)
