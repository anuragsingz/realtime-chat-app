from __future__ import annotations

from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, File, Request, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import ensure_utc, get_db
from app.models.user import User
from app.repositories.chat_repo import ChatRepository
from app.routers.deps import get_current_user
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    ProfileUpdateRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPairResponse,
    UserProfile,
)
from app.services.chat_service import to_user_profile
from app.utils.exceptions import AppError
from app.utils.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.utils.uploads import save_upload_file

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _issue_pair(db: Session, user: User, user_agent: str | None) -> TokenPairResponse:
    access_token, expires_in = create_access_token(user.id)
    refresh_token, refresh_exp = create_refresh_token(user.id)
    ChatRepository(db).store_refresh_token(
        user_id=user.id,
        token_hash=hash_token(refresh_token),
        expires_at=refresh_exp,
        user_agent=user_agent,
    )
    return TokenPairResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        user=to_user_profile(user),
    )


@router.post("/register", response_model=TokenPairResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)) -> TokenPairResponse:
    repo = ChatRepository(db)
    if repo.get_user_by_email(payload.email):
        raise AppError("An account with this email already exists.", status_code=409, code="EMAIL_TAKEN")
    if repo.get_user_by_username(payload.username):
        raise AppError("This username is already taken.", status_code=409, code="USERNAME_TAKEN")

    user = User(
        username=payload.username,
        email=payload.email,
        display_name=payload.display_name,
        hashed_password=hash_password(payload.password),
    )
    try:
        db.add(user)
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise AppError("Email or username already exists.", status_code=409, code="CONFLICT") from exc

    return _issue_pair(db, user, request.headers.get("User-Agent"))


@router.post("/login", response_model=TokenPairResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> TokenPairResponse:
    repo = ChatRepository(db)
    user = repo.get_user_by_email(payload.email)
    if not user or not verify_password(payload.password, user.hashed_password):
        raise AppError("Invalid email or password.", status_code=401, code="INVALID_CREDENTIALS")
    return _issue_pair(db, user, request.headers.get("User-Agent"))


@router.post("/refresh", response_model=TokenPairResponse)
def refresh_tokens(payload: RefreshRequest, request: Request, db: Session = Depends(get_db)) -> TokenPairResponse:
    """Rotate refresh token: revoke old token and issue a fresh access + refresh pair."""
    try:
        decoded = decode_refresh_token(payload.refresh_token)
        user_id = int(decoded["sub"])
    except jwt.PyJWTError:
        raise AppError("Invalid or expired refresh token.", status_code=401, code="INVALID_REFRESH")

    repo = ChatRepository(db)
    record = repo.get_refresh_token(hash_token(payload.refresh_token))
    if not record or record.user_id != user_id:
        raise AppError("Refresh token not recognized.", status_code=401, code="INVALID_REFRESH")
    if record.revoked_at is not None:
        # Possible token reuse attack — revoke all sessions for this user
        repo.revoke_all_user_tokens(user_id)
        raise AppError("Refresh token has been revoked. Please log in again.", status_code=401, code="TOKEN_REVOKED")
    exp = ensure_utc(record.expires_at)
    if exp and exp <= datetime.now(timezone.utc):
        raise AppError("Refresh token expired.", status_code=401, code="REFRESH_EXPIRED")

    user = repo.get_user(user_id)
    if not user:
        raise AppError("User account no longer exists.", status_code=401, code="USER_NOT_FOUND")

    repo.revoke_refresh_token(record)
    return _issue_pair(db, user, request.headers.get("User-Agent"))


@router.post("/logout")
def logout(
    payload: LogoutRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    repo = ChatRepository(db)
    if payload and payload.refresh_token:
        rec = repo.get_refresh_token(hash_token(payload.refresh_token))
        if rec and rec.user_id == current_user.id and rec.revoked_at is None:
            repo.revoke_refresh_token(rec)
    else:
        repo.revoke_all_user_tokens(current_user.id)
    return {"message": "Logged out successfully."}


@router.get("/me", response_model=UserProfile)
def get_me(current_user: User = Depends(get_current_user)) -> UserProfile:
    return to_user_profile(current_user)


@router.put("/me", response_model=UserProfile)
def update_me(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfile:
    if payload.display_name is not None:
        current_user.display_name = payload.display_name.strip()
    if "bio" in payload.model_fields_set:
        current_user.bio = payload.bio.strip() if payload.bio else None
    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    return to_user_profile(current_user)


@router.post("/me/avatar", response_model=UserProfile)
async def upload_avatar(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfile:
    storage_key, _name, _mime, _size, _is_img = await save_upload_file(file, images_only=True)
    settings = get_settings()
    current_user.avatar_url = f"{settings.public_base_url}{settings.api_v1_prefix}/uploads/files/{storage_key}"
    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    return to_user_profile(current_user)
