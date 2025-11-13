# api/routers/documents.py
from __future__ import annotations
from typing import List

from fastapi import APIRouter, Depends, UploadFile, File
from loguru import logger
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.schemas import DocumentOut, DocumentListOut, DocumentStatus
from api.models import Document, AuditLog
from api.deps import session_scope
from api.security import require_roles
from tools.pdf_io import validate_and_save_pdf
from api.rate_limit import rate_limit

router = APIRouter()

def get_db():
    with session_scope() as db:
        yield db

@router.post(
    "/upload",
    response_model=DocumentOut,
    dependencies=[Depends(rate_limit(scope="documents_upload", limit=10, window_seconds=60))],
)
async def upload_document(
    f: UploadFile = File(...),
    db: Session = Depends(get_db),
    user = Depends(require_roles("admin", "analyst")),
):
    saved = validate_and_save_pdf(f)

    # idempotency by checksum per-owner
    existing = db.scalar(
        select(Document).where(
            Document.sha256 == saved.sha256,
            Document.owner_id == user.id
        )
    )
    if existing:
        logger.info(f"upload dedupe hit: {existing.id}")
        meta = dict(existing.meta or {})
        if "page_count" not in meta and saved.page_count:
            meta["page_count"] = saved.page_count
            existing.meta = meta
            db.commit()
            db.refresh(existing)
        return DocumentOut(
            id=existing.id,
            owner_id=existing.owner_id,
            original_name=existing.original_name,
            mime=existing.mime,
            size_bytes=existing.size_bytes,
            sha256=existing.sha256,
            storage_uri=existing.storage_uri,
            status=DocumentStatus(existing.status),
            created_at=existing.created_at,
            meta=existing.meta or {},
        )

    doc = Document(
        owner_id=user.id,
        original_name=saved.original_name,
        mime=saved.mime,
        size_bytes=saved.size_bytes,
        sha256=saved.sha256,
        storage_uri=saved.storage_uri,
        status="uploaded",
        meta={"page_count": saved.page_count},
    )
    db.add(doc)
    db.flush()

    db.add(AuditLog(
        actor_id=user.id,
        action="UPLOAD_ACCEPTED",
        entity="document",
        entity_id=doc.id,
        meta={
            "sha256": saved.sha256,
            "mime": saved.mime,
            "size": saved.size_bytes,
            "page_count": saved.page_count,
        },
    ))
    db.commit()

    return DocumentOut(
        id=doc.id,
        owner_id=doc.owner_id,
        original_name=doc.original_name,
        mime=doc.mime,
        size_bytes=doc.size_bytes,
        sha256=doc.sha256,
        storage_uri=doc.storage_uri,
        status=DocumentStatus(doc.status),
        created_at=doc.created_at,
        meta=doc.meta or {},
    )

@router.get("", response_model=DocumentListOut)
async def list_documents(
    db: Session = Depends(get_db),
    user = Depends(require_roles("admin", "analyst", "viewer")),
):
    rows = db.scalars(
        select(Document)
        .where(Document.owner_id == user.id)
        .order_by(Document.created_at.desc())
    ).all()
    items = [
        DocumentOut(
            id=r.id, owner_id=r.owner_id, original_name=r.original_name, mime=r.mime,
            size_bytes=r.size_bytes, sha256=r.sha256, storage_uri=r.storage_uri,
            status=DocumentStatus(r.status), created_at=r.created_at,
            meta=r.meta or {},
        )
        for r in rows
    ]
    return DocumentListOut(items=items)
