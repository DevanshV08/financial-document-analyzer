# jobs/pipeline.py
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, Any, Tuple

import requests
from loguru import logger
from pydantic import ValidationError

from api.contracts import FinancialReport


# PDF text extraction helpers

def _try_pdfplumber(p: Path, max_pages: int | None = None) -> Tuple[str, Dict[str, Any]]:
    try:
        import pdfplumber
    except Exception as e:
        raise RuntimeError(f"pdfplumber not available: {e}")

    text_chunks: list[str] = []
    with p.open("rb") as rf, pdfplumber.open(rf) as pdf:
        total = len(pdf.pages)
        upto = min(total, max_pages) if max_pages else total
        for i in range(upto):
            try:
                t = pdf.pages[i].extract_text() or ""
            except Exception:
                t = ""
            text_chunks.append(t.strip())
    text = "\n\n".join(text_chunks).strip()
    return text, {"engine": "pdfplumber", "pages": total}


def _try_pypdf(p: Path, max_pages: int | None = None) -> Tuple[str, Dict[str, Any]]:
    try:
        from pypdf import PdfReader
    except Exception as e:
        raise RuntimeError(f"pypdf not available: {e}")

    reader = PdfReader(str(p))
    total = len(reader.pages)
    upto = min(total, max_pages) if max_pages else total
    out: list[str] = []
    for i in range(upto):
        try:
            out.append(reader.pages[i].extract_text() or "")
        except Exception:
            out.append("")
    text = "\n".join(out).strip()
    return text, {"engine": "pypdf", "pages": total}


def extract_text(storage_uri: str, max_pages: int | None = None) -> Tuple[str, Dict[str, Any]]:
    """
    Try pdfplumber first (if installed), fall back to pypdf.
    Returns (text, metrics) or raises RuntimeError if both fail.
    """
    p = Path(storage_uri)
    if not p.exists():
        raise FileNotFoundError(f"missing file: {p}")

    try:
        return _try_pdfplumber(p, max_pages=max_pages)
    except Exception as e:
        logger.warning(f"pdfplumber path failed: {e}")

    try:
        return _try_pypdf(p, max_pages=max_pages)
    except Exception as e:
        logger.error(f"pypdf path failed: {e}")

    raise RuntimeError("All PDF extraction strategies failed")


# JSON parsing helpers

def _parse_json_strict(s: str) -> Dict[str, Any]:
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        start = s.find("{")
        end = s.rfind("}")
        if start >= 0 and end > start:
            return json.loads(s[start:end + 1])
        raise


# Gemini invocation

def _gemini_generate_json(text: str) -> str:
    """
    Calls Gemini (generateContent) asking for JSON only.
    Returns the raw model text (expected to be JSON).
    """
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set")

    model = os.getenv("LLM_MODEL", "gemini-2.0-flash")
    base = "https://generativelanguage.googleapis.com"
    gen_url = f"{base}/v1beta/models/{model}:generateContent?key={api_key}"

    system = (
        "You are a precise financial document analyst. "
        "Return ONLY valid JSON for the schema. No commentary, no code fences."
    )

    # Keep prompt bounded; 6000 chars fits well for a summary pass
    user = f"""
Extract a structured summary from this text.

SCHEMA (keys & types):
{FinancialReport.model_json_schema()}

TEXT:
{text[:6000]}
""".strip()

    # Gemini generateContent expects:
    # { "contents": [ { "role": "user", "parts": [ { "text": "..." } ] } ] }
    # Add a system hint via a leading "system" role message if supported;
    # For v1beta, we inline the instruction at the start of the user text.
    payload = {
        "contents": [
            {"role": "user", "parts": [{"text": system + "\n\n" + user}]}
        ],
        "generationConfig": {
            "temperature": 0.0,
        }
    }

    resp = requests.post(gen_url, json=payload, timeout=60)
    if resp.status_code != 200:
        raise RuntimeError(f"Gemini HTTP {resp.status_code}: {resp.text}")

    data = resp.json()
    # Typical success shape:
    # { "candidates": [ { "content": { "parts": [ { "text": "...json..." } ] } } ], ... }
    try:
        candidates = data.get("candidates", [])
        if not candidates:
            raise KeyError("no candidates")
        parts = candidates[0]["content"]["parts"]
        if not parts or "text" not in parts[0]:
            raise KeyError("no text in parts")
        return parts[0]["text"]
    except Exception as e:
        raise RuntimeError(f"Unexpected Gemini response: {e}; body={json.dumps(data)[:800]}")


def summarize_financial(text: str) -> Dict[str, Any]:
    """
    Ask the model for a FinancialReport JSON. If parsing/validation fails,
    return a minimal, safe payload so the UI still has something to show.
    """
    raw = _gemini_generate_json(text)

    try:
        data = _parse_json_strict(raw)
        rep = FinancialReport(**data)
        return rep.model_dump()
    except (json.JSONDecodeError, ValidationError) as e:
        logger.warning(f"FinancialReport validation failed, returning raw fallback: {e}")
        head = text[:1200]
        return {
            "company": None,
            "period": None,
            "currency": None,
            "kpis": {},
            "guidance": None,
            "risks": None,
            "highlights": [],
            "raw_summary": head,
        }


# Worker-facing helpers

def make_financial_summary(storage_uri: str) -> Dict[str, Any]:
    """
    Extract text and produce a structured (or fallback) financial summary.
    Returns a dict with 'result' and 'metrics'.
    """
    text, m = extract_text(storage_uri, max_pages=None)
    report = summarize_financial(text)
    return {
        "result": report,
        "metrics": {
            "engine": m.get("engine"),
            "pages": m.get("pages"),
            "chars": len(text),
        },
    }


def verify_document(storage_uri: str) -> Dict[str, Any]:
    """
    Lightweight check for 'verification' kind: existence, size, basic probe.
    """
    p = Path(storage_uri)
    exists = p.exists()
    size = p.stat().st_size if exists else 0
    engine = None
    pages = None

    if exists:
        try:
            _, probe = extract_text(storage_uri, max_pages=1)
            engine = probe.get("engine")
            pages = probe.get("pages")
        except Exception as e:
            logger.warning(f"verify probe failed: {e}")

    return {
        "result": {"exists": exists, "size_bytes": size, "engine": engine, "pages": pages},
        "metrics": {"probe": True},
    }
