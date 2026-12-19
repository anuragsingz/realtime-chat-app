from __future__ import annotations

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.utils.exceptions import AppError
from app.utils.security import decode_access_token

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError("Authentication required.", status_code=401, code="UNAUTHORIZED")
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])
    except jwt.ExpiredSignatureError:
        raise AppError("Access token expired.", status_code=401, code="TOKEN_EXPIRED")
    except (jwt.PyJWTError, KeyError, ValueError):
        raise AppError("Invalid access token.", status_code=401, code="INVALID_TOKEN")

    user = db.get(User, user_id)
    if not user:
        raise AppError("User account not found.", status_code=401, code="USER_NOT_FOUND")
    return user
