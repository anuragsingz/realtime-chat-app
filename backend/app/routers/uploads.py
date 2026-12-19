from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.message import Attachment
from app.models.user import User
from app.routers.deps import get_current_user
from app.schemas.chat import AttachmentResponse
from app.services.chat_service import to_attachment_response
from app.utils.uploads import resolve_safe_upload_path, save_upload_file

router = APIRouter(prefix="/uploads", tags=["Uploads"])


@router.post("", response_model=AttachmentResponse, status_code=status.HTTP_201_CREATED)
async def upload_attachment(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AttachmentResponse:
    storage_key, safe_name, mime, size_bytes, is_image = await save_upload_file(file, images_only=False)
    att = Attachment(
        uploaded_by=current_user.id,
        storage_key=storage_key,
        original_name=safe_name,
        mime_type=mime,
        size_bytes=size_bytes,
        is_image=is_image,
    )
    db.add(att)
    db.commit()
    db.refresh(att)
    return to_attachment_response(att)


@router.get("/files/{storage_key}")
def get_uploaded_file(storage_key: str) -> FileResponse:
    path = resolve_safe_upload_path(storage_key)
    return FileResponse(path=path)
