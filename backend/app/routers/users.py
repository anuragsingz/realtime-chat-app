from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.repositories.chat_repo import ChatRepository
from app.routers.deps import get_current_user
from app.schemas.auth import UserSummary
from app.services.chat_service import to_user_summary
from app.websocket.manager import ws_manager

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/search", response_model=list[UserSummary])
def search_users(
    q: str = Query(default="", max_length=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[UserSummary]:
    users = ChatRepository(db).search_users(q, exclude_user_id=current_user.id, limit=25)
    online_map = ws_manager.get_online_map([u.id for u in users])
    return [to_user_summary(u, online_map.get(u.id, False)) for u in users]
