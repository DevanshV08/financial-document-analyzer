from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.deps import session_scope
from api.models import Analysis, Document, User
from api.schemas import AdminUserSummary, AdminUserActivity, DocumentOut, AnalysisOut, DocumentStatus, AnalysisKind, AnalysisStatus
from api.security import require_roles


router = APIRouter()


def get_db():
    with session_scope() as db:
        yield db


def _doc_to_schema(doc: Document) -> DocumentOut:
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


def _analysis_to_schema(analysis: Analysis) -> AnalysisOut:
    return AnalysisOut(
        id=analysis.id,
        document_id=analysis.document_id,
        kind=AnalysisKind(analysis.kind),
        status=AnalysisStatus(analysis.status),
        error=analysis.error,
        metrics=analysis.metrics or {},
        result=analysis.result,
        created_at=analysis.created_at,
        finished_at=analysis.finished_at,
    )


@router.get("/users", response_model=list[AdminUserSummary], dependencies=[Depends(require_roles("admin"))])
def list_users(db: Session = Depends(get_db)):
    users = db.scalars(select(User).order_by(User.created_at.asc())).all()
    summaries: list[AdminUserSummary] = []
    for user in users:
        doc_count = db.scalar(select(func.count()).where(Document.owner_id == user.id)) or 0
        analysis_count = db.scalar(
            select(func.count()).join(Document, Document.id == Analysis.document_id).where(Document.owner_id == user.id)
        ) or 0
        last_doc = db.scalar(
            select(Document.created_at)
            .where(Document.owner_id == user.id)
            .order_by(Document.created_at.desc())
        )
        last_analysis = db.scalar(
            select(Analysis.created_at)
            .join(Document, Document.id == Analysis.document_id)
            .where(Document.owner_id == user.id)
            .order_by(Analysis.created_at.desc())
        )
        summaries.append(
            AdminUserSummary(
                id=user.id,
                email=user.email,
                role=user.role,
                created_at=user.created_at,
                document_count=doc_count,
                analysis_count=analysis_count,
                last_document_at=last_doc,
                last_analysis_at=last_analysis,
            )
        )
    return summaries


@router.get(
    "/users/{user_id}",
    response_model=AdminUserActivity,
    dependencies=[Depends(require_roles("admin"))],
)
def get_user_activity(user_id: UUID, db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    doc_count = db.scalar(select(func.count()).where(Document.owner_id == user.id)) or 0
    analysis_count = db.scalar(
        select(func.count()).join(Document, Document.id == Analysis.document_id).where(Document.owner_id == user.id)
    ) or 0

    documents = db.scalars(
        select(Document)
        .where(Document.owner_id == user.id)
        .order_by(Document.created_at.desc())
        .limit(5)
    ).all()

    analyses = db.scalars(
        select(Analysis)
        .join(Document, Document.id == Analysis.document_id)
        .where(Document.owner_id == user.id)
        .order_by(Analysis.created_at.desc())
        .limit(5)
    ).all()

    last_doc = db.scalar(
        select(Document.created_at)
        .where(Document.owner_id == user.id)
        .order_by(Document.created_at.desc())
    )
    last_analysis = db.scalar(
        select(Analysis.created_at)
        .join(Document, Document.id == Analysis.document_id)
        .where(Document.owner_id == user.id)
        .order_by(Analysis.created_at.desc())
    )

    summary = AdminUserSummary(
        id=user.id,
        email=user.email,
        role=user.role,
        created_at=user.created_at,
        document_count=doc_count,
        analysis_count=analysis_count,
        last_document_at=last_doc,
        last_analysis_at=last_analysis,
    )

    return AdminUserActivity(
        user=summary,
        documents=[_doc_to_schema(doc) for doc in documents],
        analyses=[_analysis_to_schema(a) for a in analyses],
    )
