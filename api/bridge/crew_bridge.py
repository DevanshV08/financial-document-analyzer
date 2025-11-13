# api/bridge/crewai_bridge.py
from __future__ import annotations
from pathlib import Path
from typing import Any, Dict

from crewai import Crew, Process

from tools import FinancialDocumentTool

# Import your original agents & tasks (unchanged files at repo root)
from agents import financial_analyst
from task import analyze_financial_document


def _extract_text(path: str, max_chars: int = 6000) -> str:
    p = Path(path)
    if not p.exists():
        return ""
    try:
        return FinancialDocumentTool.read_pdf(str(p), max_chars=max_chars)
    except Exception:
        return ""


def run_crewai_analysis(query: str, file_path: str) -> Dict[str, Any]:
    """
    input so the agent sees the document content without changing tools.py.
    """
    doc_text = _extract_text(file_path, max_chars=6000)
    composite_query = f"{query.strip()}\n\n--- DOCUMENT TEXT (truncated) ---\n{doc_text}"

    crew = Crew(
        agents=[financial_analyst],
        tasks=[analyze_financial_document],
        process=Process.sequential,
        verbose=False,
    )
    # The original task template uses only {query}, so we pass our composite content there.
    result = crew.kickoff(inputs={"query": composite_query, "document_path": file_path})

    # Crew returns an object; stringify defensively for API
    return {
        "query_used": query,
        "doc_chars": len(doc_text),
        "crew_output": str(result),
    }
