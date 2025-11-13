from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, constr
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from api.deps import get_db
from api.models import User
from api.config import settings
from api.schemas import TokenOut, UserOut, UserRole
from api.security import (
    create_access_token,
    hash_password,
    verify_password,
    get_current_user,
    optional_current_user,
)

router = APIRouter()


class RegisterRequest(BaseModel):
    email: EmailStr
    password: constr(min_length=8)
    role: UserRole = UserRole.analyst


class LoginRequest(BaseModel):
    email: EmailStr
    password: constr(min_length=1)


@router.post("/register", response_model=UserOut, tags=["auth"])
def register_user(
    payload: RegisterRequest,
    db: Session = Depends(get_db),
    maybe_current: User | None = Depends(optional_current_user),
):
    total_users = db.scalar(select(func.count()).select_from(User)) or 0
    if total_users > 0 and (maybe_current is None or maybe_current.role != UserRole.admin.value):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin token required")
    role_value = payload.role.value if total_users > 0 else UserRole.admin.value

    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

    user = User(email=payload.email, pw_hash=hash_password(payload.password), role=role_value)
    db.add(user)
    db.flush()
    return UserOut(id=user.id, email=user.email, role=UserRole(user.role), created_at=user.created_at)


@router.post("/login", response_model=TokenOut, tags=["auth"])
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email))
    if not user or not verify_password(payload.password, user.pw_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    token = create_access_token(subject=user.id, role=user.role)
    return TokenOut(access_token=token, expires_in=settings.JWT_EXPIRES_MIN * 60)


@router.get("/me", response_model=UserOut, tags=["auth"])
def get_me(user: User = Depends(get_current_user)):
    return UserOut(id=user.id, email=user.email, role=UserRole(user.role), created_at=user.created_at)
