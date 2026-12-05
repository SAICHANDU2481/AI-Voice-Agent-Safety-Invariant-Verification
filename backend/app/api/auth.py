"""Authentication endpoints (JWT login & current user profile)."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import (
    TokenPayload,
    create_access_token,
    get_current_user,
    verify_password,
)
from app.database.session import get_async_db
from app.models.entities import AuditLog, User
from app.schemas.safety import LoginRequest

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


@router.post("/login")
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_async_db)):
    user = (
        await db.execute(
            select(User).options(selectinload(User.role)).where(User.username == payload.username)
        )
    ).scalar_one_or_none()

    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    token = create_access_token(
        user_id=user.id,
        username=user.username,
        role=user.role.name,
    )
    db.add(
        AuditLog(
            actor_id=user.id,
            actor_role=user.role.name,
            action="USER_LOGIN",
            resource_type="user",
            resource_id=user.id,
            details_json={"username": user.username},
        )
    )
    await db.commit()

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "role": user.role.name,
        },
    }


@router.get("/me")
async def get_me(current_user: TokenPayload = Depends(get_current_user)):
    return {
        "user_id": current_user.sub,
        "username": current_user.username,
        "role": current_user.role,
    }
