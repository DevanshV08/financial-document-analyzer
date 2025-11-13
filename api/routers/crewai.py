from __future__ import annotations

import os
from uuid import UUID
from sqlalchemy.orm import Session
from api.deps import SessionLocal
from api.models import Document

from pathlib import Path
from typing import Any, Dict

from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends
from pydantic import BaseModel

try:
    from crewai import Crew, Process
    from agents import financial_analyst                # original names
    from task import analyze_financial_document as crew_task
    CREW_AVAILABLE = True
except Exception:
    CREW_AVAILABLE = False

# Your working LLM pipeline (Gemini-backed)
try:
    from jobs.pipeline import summarize_financial, extract_text
    PIPELINE_AVAILABLE = True
except Exception:
    PIPELINE_AVAILABLE = False

# Optional: use our robust PDF reader to feed the pipeline
try:
    from tools import FinancialDocumentTool
    HAVE_PDF_TOOL = True
except Exception:
    HAVE_PDF_TOOL = False

from api.security import require_roles
from api.rate_limit import rate_limit

router = APIRouter()

DATA_DIR = Path("data")
LEGACY_SAMPLE = DATA_DIR / "sample.pdf"


class CrewResult(BaseModel):
    status: str
    strategy: str
    file_processed: str
    crew_output: Any | None = None
    structured_summary: Dict[str, Any] | None = None


def _prepare_legacy_from_storage(storage_uri: str) -> Path:
    """
    Copy/overwrite the legacy path (data/sample.pdf) from a stored file path,
    so the original Crew tools (which default to data/sample.pdf) will read it.
    """
    src = Path(storage_uri)
    if not src.exists():
        raise FileNotFoundError(f"Stored file not found: {src}")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LEGACY_SAMPLE.write_bytes(src.read_bytes())
    return LEGACY_SAMPLE

def _save_upload_legacy(upl: UploadFile) -> Path:
    """
    Save to data/sample.pdf so the original tool/task can read it
    without any changes (they default to that path).
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    raw = upl.file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty file upload.")
    LEGACY_SAMPLE.write_bytes(raw)
    return LEGACY_SAMPLE

def _run_crew(query: str, doc_path: Path) -> str:
    """
    Run the original Crew (agents.py + task.py).
    Those files assume the PDF lives at data/sample.pdf.
    """
    if not CREW_AVAILABLE:
        raise RuntimeError("CrewAI stack not available")

    financial_crew = Crew(
        agents=[financial_analyst],
        tasks=[crew_task],
        process=Process.sequential,
        verbose=True,
    )
    # Original task reads default path; only 'query' is required
    return str(
        financial_crew.kickoff(
            {
                "query": (query or "").strip(),
                "document_path": str(doc_path),
            }
        )
    )

def _run_pipeline_from_file(path: Path) -> Dict[str, Any]:
    """
    Produce structured JSON (FinancialReport-like) using our validated pipeline.
    """
    if not PIPELINE_AVAILABLE:
        raise RuntimeError("LLM pipeline not available")

    try:
        text, _ = extract_text(str(path))
        return summarize_financial(text)
    except Exception:
        if HAVE_PDF_TOOL:
            text = FinancialDocumentTool.read_pdf(str(path))
            return summarize_financial(text)
        raise

@router.post(
    "/analyze/by-id/{document_id}",
    response_model=CrewResult,
    tags=["CrewAI"],
    dependencies=[Depends(rate_limit(scope="crewai_analyze", limit=5, window_seconds=60))],
)
async def analyze_with_crewai_by_id(
    document_id: UUID,
    query: str = Form(default="Extract KPIs, risks, and a concise executive summary."),
    user=Depends(require_roles("admin", "analyst")),
):
    """
    Analyze an already-uploaded document by its document_id.
    1) Load storage path from DB
    2) Copy to data/sample.pdf for the legacy Crew tools
    3) Run Crew → Gemini pipeline (fallback) and return both outputs
    """
    # 1) fetch document path
    db: Session = SessionLocal()
    try:
        doc = db.get(Document, document_id)
        if not doc or not doc.storage_uri:
            raise HTTPException(status_code=404, detail="Document not found")
        saved_path = _prepare_legacy_from_storage(doc.storage_uri)
    finally:
        db.close()

    crew_text: str | None = None
    structured: Dict[str, Any] | None = None
    strategy = "crew"

    # 2) Try Crew first
    try:
        crew_text = _run_crew(query=query, doc_path=saved_path)
    except Exception as crew_err:
        strategy = "pipeline_fallback"
        try:
            structured = _run_pipeline_from_file(saved_path)
        except Exception as pipe_err:
            raise HTTPException(
                status_code=500,
                detail=f"Crew failed: {crew_err}; Pipeline fallback failed: {pipe_err}"
            )

    # 3) If Crew ran, still compute structured summary
    if crew_text is not None and structured is None:
        try:
            structured = _run_pipeline_from_file(saved_path)
        except Exception as e:
            structured = {"error": f"Pipeline summary failed: {e}"}

    # 4) (Do NOT delete stored files when analyzing by id)
    return CrewResult(
        status="success",
        strategy=strategy,
        file_processed=Path(doc.storage_uri).name if doc and doc.storage_uri else "",
        crew_output=crew_text,
        structured_summary=structured,
    )
