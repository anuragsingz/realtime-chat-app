from __future__ import annotations

import os
import re
import uuid
from pathlib import Path

from fastapi import UploadFile

from app.config import get_settings
from app.utils.exceptions import AppError

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
FILE_EXTENSIONS = {
    ".pdf",
    ".txt",
    ".csv",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".zip",
    ".json",
    ".md",
}
ALLOWED_EXTENSIONS = IMAGE_EXTENSIONS | FILE_EXTENSIONS

ALLOWED_MIMES = {
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
    "application/pdf",
    "text/plain",
    "text/csv",
    "text/markdown",
    "application/json",
    "application/zip",
    "application/x-zip-compressed",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/octet-stream",
}


def sanitize_filename(filename: str | None) -> str:
    base = os.path.basename(filename or "file")
    base = re.sub(r"[^a-zA-Z0-9._-]", "_", base).strip("._")
    return (base or "file")[:120]


async def save_upload_file(file: UploadFile, *, images_only: bool = False) -> tuple[str, str, str, int, bool]:
    """
    Validate and save an uploaded file with a random UUID storage key.
    Returns (storage_key, safe_original_name, mime_type, size_bytes, is_image).
    """
    settings = get_settings()
    safe_name = sanitize_filename(file.filename)
    ext = Path(safe_name).suffix.lower()

    allowed = IMAGE_EXTENSIONS if images_only else ALLOWED_EXTENSIONS
    if ext not in allowed:
        raise AppError(
            f"Unsupported file type '{ext or 'unknown'}'. Allowed: {', '.join(sorted(allowed))}",
            status_code=400,
            code="INVALID_FILE_TYPE",
        )

    mime = (file.content_type or "application/octet-stream").lower().split(";")[0].strip()
    if images_only and not mime.startswith("image/"):
        raise AppError("Only image files are allowed for avatars.", status_code=400, code="INVALID_IMAGE")
    if not images_only and mime not in ALLOWED_MIMES:
        raise AppError(f"Unsupported MIME type '{mime}'.", status_code=400, code="INVALID_MIME")

    content = await file.read()
    size_bytes = len(content)
    if size_bytes == 0:
        raise AppError("Uploaded file is empty.", status_code=400, code="EMPTY_FILE")
    if size_bytes > settings.max_upload_bytes:
        raise AppError(
            f"File exceeds maximum size of {settings.max_upload_size_mb} MB.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    storage_key = f"{uuid.uuid4().hex}{ext}"
    dest = settings.upload_path / storage_key
    dest.write_bytes(content)

    is_image = ext in IMAGE_EXTENSIONS
    return storage_key, safe_name, mime, size_bytes, is_image


def resolve_safe_upload_path(storage_key: str) -> Path:
    """Prevent path traversal when serving stored files."""
    clean_key = os.path.basename(storage_key)
    root = get_settings().upload_path.resolve()
    target = (root / clean_key).resolve()
    if not str(target).startswith(str(root)) or not target.is_file():
        raise AppError("File not found.", status_code=404, code="FILE_NOT_FOUND")
    return target
