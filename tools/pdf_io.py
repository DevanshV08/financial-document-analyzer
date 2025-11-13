# tools/pdf_io.py
from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import Optional

from fastapi import HTTPException, UploadFile
from pypdf import PdfReader
from pydantic import BaseModel

from api.config import settings

ALLOWED_EXTS = {".pdf"}
ALLOWED_MIME = {"application/pdf", "application/x-pdf"}


class SavedPDF(BaseModel):
    original_name: str
    mime: str
    size_bytes: int
    sha256: str
    storage_uri: str
    page_count: int


def _ensure_pdf_is_readable(contents: bytes) -> int:
    """Load the PDF from memory, ensuring it isn't encrypted/corrupted."""
    bio = io.BytesIO(contents)
    try:
        reader = PdfReader(bio)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Corrupted or unsupported PDF: {exc}") from exc

    if reader.is_encrypted:
        try:
            decrypted = reader.decrypt("")
        except Exception as exc:
            raise HTTPException(
                status_code=415,
                detail="Encrypted/password-protected PDFs require a password, which is not supported.",
            ) from exc
        if decrypted not in (1, True):
            raise HTTPException(
                status_code=415,
                detail="Encrypted/password-protected PDFs require a password, which is not supported.",
            )

    try:
        page_count = len(reader.pages)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Unable to read PDF pages: {exc}") from exc

    if page_count == 0:
        raise HTTPException(status_code=400, detail="PDF appears to have no pages")
    return page_count


def _validate_mime(file: UploadFile, contents: bytes) -> str:
    provided = (file.content_type or "").split(";")[0].strip().lower()
    if provided and provided not in ALLOWED_MIME:
        raise HTTPException(status_code=415, detail="Only PDF uploads are accepted")
    if not contents.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="Invalid PDF header signature")
    return provided or "application/pdf"


def validate_and_save_pdf(file: UploadFile) -> SavedPDF:
    contents = file.file.read()
    file.file.seek(0)

    size = len(contents)
    if size == 0:
        raise HTTPException(status_code=400, detail="Empty file")

    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if size > max_bytes:
        raise HTTPException(status_code=413, detail=f"File exceeds {settings.MAX_UPLOAD_MB} MB limit")

    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise HTTPException(status_code=415, detail="Only .pdf files are allowed")

    mime = _validate_mime(file, contents)
    page_count = _ensure_pdf_is_readable(contents)

    sha = hashlib.sha256(contents).hexdigest()
    store_dir = Path(settings.STORAGE_DIR)
    store_dir.mkdir(parents=True, exist_ok=True)
    out_path = store_dir / f"{sha}.pdf"

    if not out_path.exists():
        out_path.write_bytes(contents)

    return SavedPDF(
        original_name=file.filename or "document.pdf",
        mime=mime,
        size_bytes=size,
        sha256=sha,
        storage_uri=str(out_path.as_posix()),
        page_count=page_count,
    )
