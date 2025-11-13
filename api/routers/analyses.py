# api/routers/analyses.py

from __future__ import annotations
from uuid import UUID
import os

from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger
from redis import Redis
from rq import Queue, Retry
from sqlalchemy.orm import Session

from api.models import Document, Analysis
from api.schemas import AnalysisOut, AnalysisKind, AnalysisStatus
from api.security import require_roles
from api.rate_limit import rate_limit

router = APIRouter()

def get_db():
    # local import avoids any circular/late-binding surprises
    from api.deps import session_scope
    with session_scope() as db:
        yield db

redis = Redis.from_url(os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"))
q     = Queue(os.getenv("RQ_QUEUE", "analyses"), connection=redis)
DEFAULT_RETRY = Retry(max=3, interval=[30, 90, 180])

@router.post(
    "/enqueue",
    response_model=AnalysisOut,
    dependencies=[Depends(rate_limit(scope="analyses_enqueue", limit=10, window_seconds=60))],
)
def enqueue_analysis(
    document_id: UUID = Query(...),
    kind: AnalysisKind = AnalysisKind.financial_summary,
    db: Session = Depends(get_db),
    user = Depends(require_roles("admin", "analyst")),
):
    doc = db.get(Document, document_id)
    if not doc or doc.owner_id != user.id:
        raise HTTPException(status_code=404, detail="document not found")

    a = Analysis(document_id=doc.id, kind=kind.value, status="queued", metrics={})
    db.add(a); db.flush()

    job = q.enqueue(
        "jobs.jobs.analysis_job",
        str(doc.id),
        kind.value,
        job_timeout=1800,
        retry=DEFAULT_RETRY,
        result_ttl=86400,
    )
    logger.info(f"enqueued analysis={a.id} job={job.id}")
    db.commit()

    return AnalysisOut(
        id=a.id, document_id=a.document_id, kind=AnalysisKind(a.kind),
        status=AnalysisStatus(a.status), error=a.error, metrics=a.metrics,
        result=a.result, created_at=a.created_at, finished_at=a.finished_at
    )

@router.get("/{analysis_id}", response_model=AnalysisOut)
def get_analysis(
    analysis_id: UUID,
    db: Session = Depends(get_db),
    user = Depends(require_roles("admin", "analyst", "viewer")),
):
    a = db.get(Analysis, analysis_id)
    if not a:
        raise HTTPException(status_code=404, detail="analysis not found")
    doc = db.get(Document, a.document_id)
    if not doc or doc.owner_id != user.id:
        raise HTTPException(status_code=404, detail="analysis not found")
    return AnalysisOut(
        id=a.id, document_id=a.document_id, kind=AnalysisKind(a.kind),
        status=AnalysisStatus(a.status), error=a.error, metrics=a.metrics,
        result=a.result, created_at=a.created_at, finished_at=a.finished_at
    )
