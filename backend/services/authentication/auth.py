from fastapi import APIRouter, Depends

from backend.services.authentication.dbs import User
from backend.services.authentication.schema import UserCreate, UserRead, UserUpdate
from backend.services.authentication.users import (
    auth_backend,
    current_active_user,
    fastapi_users,
)


router = APIRouter()


router.include_router(
    fastapi_users.get_auth_router(auth_backend), prefix="/auth/cookie", tags=["auth"]
)
router.include_router(
    fastapi_users.get_register_router(UserRead, UserCreate),
    prefix="/auth",
    tags=["auth"],
)
# There is no email sender yet, so the reset-password and verify routes are not
# mounted. They previously existed and printed their tokens to the server log —
# a reset token in a log is a password. Restore both routes together with the
# mail transport, not before it.
router.include_router(
    fastapi_users.get_users_router(UserRead, UserUpdate),
    prefix="/users",
    tags=["users"],
)


@router.get("/authenticated-route")
async def authenticated_route(user: User = Depends(current_active_user)):  # noqa: B008 for now
    return {"message": f"Hello {user.email}!"}
