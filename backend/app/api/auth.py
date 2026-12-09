"""Auth endpoints: register / login / me / preferences."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.security import (create_access_token, get_current_user, hash_password,
                             verify_password)
from ..db import get_db
from ..models.user import User, UserPreference
from ..schemas.api import (LoginRequest, RegisterRequest, TokenResponse, UserOut,
                           UserUpdateRequest)

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    exists = db.execute(select(User).where(User.email == body.email.lower())).scalar_one_or_none()
    if exists:
        raise HTTPException(409, "Email already registered")
    user = User(email=body.email.lower(), password_hash=hash_password(body.password),
                display_name=body.display_name or body.email.split("@")[0])
    db.add(user)
    db.flush()
    db.add(UserPreference(user_id=user.id))
    db.commit()
    return TokenResponse(access_token=create_access_token(user.id, user.role),
                         role=user.role, user_id=user.id)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.email == body.email.lower())).scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid credentials")
    if not user.is_active:
        raise HTTPException(403, "Account disabled")
    return TokenResponse(access_token=create_access_token(user.id, user.role),
                         role=user.role, user_id=user.id)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
def update_me(body: UserUpdateRequest, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    if body.display_name is not None:
        user.display_name = body.display_name
    if body.timezone is not None:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(body.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise HTTPException(422, "Unknown timezone")
        user.timezone = body.timezone
    if body.language is not None:
        user.language = body.language
    db.commit()
    return user