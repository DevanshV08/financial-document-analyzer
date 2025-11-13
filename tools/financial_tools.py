from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from loguru import logger
from pypdf import PdfReader
from crewai.tools import BaseTool
from pydantic import BaseModel, Field

# Optional web search (degrades gracefully if no key)
try:
    from crewai_tools.tools.serper_dev_tool import SerperDevTool

    SERPER_KEY = os.getenv("SERPER_API_KEY") or os.getenv("SERPER_KEY")
    search_tool = SerperDevTool() if SERPER_KEY else None
except Exception:
    search_tool = None

# Reuse the Gemini-backed summarizer
from jobs.pipeline import summarize_financial as _summarize_financial


class FinancialDocumentTool:
    """Utilities to read/clean PDF text for downstream analysis."""

    @staticmethod
    def read_pdf(path: str = "data/sample.pdf", max_chars: Optional[int] = None) -> str:
        """
        Read all pages from a PDF and return a normalized text blob.
        Raises FileNotFoundError or ValueError on invalid input.
        """
        if not path:
            raise ValueError("Missing path")

        p = Path(path)
        if not p.exists() or not p.is_file():
            raise FileNotFoundError(f"File not found: {p}")
        if p.suffix.lower() != ".pdf":
            raise ValueError("Only .pdf files are supported")

        reader = PdfReader(str(p))
        text_parts = []
        for i, page in enumerate(reader.pages):
            try:
                extracted = page.extract_text() or ""
            except Exception as exc:
                logger.warning(f"Page {i} extract_text failed: {exc}")
                extracted = ""
            text_parts.append(extracted)

        text = "\n".join(text_parts)
        # normalize whitespace
        text = "\n".join(line.strip() for line in text.splitlines())
        while "\n\n\n" in text:
            text = text.replace("\n\n\n", "\n\n")
        if max_chars:
            text = text[:max_chars]
        return text

    @staticmethod
    def read_data_tool(path: str = "data/sample.pdf") -> str:
        """Backwards-compat wrapper so legacy agents/tasks can call the old name."""
        return FinancialDocumentTool.read_pdf(path)

    @staticmethod
    async def read_data_tool_async(path: str = "data/sample.pdf") -> str:
        """Async variant; some crew setups call tools as coroutines."""
        return FinancialDocumentTool.read_pdf(path)


class _CrewReadPDFParams(BaseModel):
    path: str = Field(default="data/sample.pdf", description="Path to the PDF file to read.")


class _CrewReadPDFTool(BaseTool):
    """CrewAI-compatible tool wrapper so agents can invoke the PDF reader."""

    name: str = "read_financial_document"
    description: str = (
        "Use this to read financial PDFs. Provide the absolute or relative file path; "
        "it returns normalized text extracted from every page."
    )
    args_schema: type[BaseModel] = _CrewReadPDFParams

    def _run(self, path: Optional[str] = None) -> str:
        target = path or "data/sample.pdf"
        try:
            return FinancialDocumentTool.read_pdf(target)
        except FileNotFoundError:
            default_path = "data/sample.pdf"
            if target != default_path and Path(default_path).exists():
                logger.warning(
                    "Tool requested missing path '%s'; falling back to %s",
                    target,
                    default_path,
                )
                return FinancialDocumentTool.read_pdf(default_path)
            raise

    def __call__(self, *args, **kwargs):
        return self._run(*args, **kwargs)


class FinancialAnalysisTool:
    """Calls the LLM pipeline to produce a structured FinancialReport dict."""

    @staticmethod
    def summarize(text: str, query: Optional[str] = None) -> dict:
        if not text or not isinstance(text, str):
            raise ValueError("Empty text passed to summarize()")

        framed = text if not query else f"USER QUESTION:\n{query.strip()}\n\nDOCUMENT:\n{text}"
        report = _summarize_financial(framed)
        if not isinstance(report, dict):
            raise RuntimeError("Pipeline did not return a dict")
        return report


FinancialDocumentTool.crewai_tool = _CrewReadPDFTool()

__all__ = [
    "FinancialDocumentTool",
    "FinancialAnalysisTool",
    "search_tool",
]
