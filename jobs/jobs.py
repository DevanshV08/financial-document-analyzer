# jobs/jobs.py
from __future__ import annotations

import os
import json
import re
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from dotenv import load_dotenv
from loguru import logger
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.deps import SessionLocal
from api.models import Document, Analysis
from jobs import pipeline  # summarize_financial() must be implemented there
try:
    from redis import Redis
except Exception:
    Redis = None

load_dotenv()

REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
CACHE_TTL_SECONDS = int(os.getenv("SUMMARY_CACHE_TTL", "86400"))
_cache: Optional["Redis"] = None
if Redis:
    try:
        _cache = Redis.from_url(REDIS_URL, decode_responses=True)
    except Exception as cache_exc:
        logger.warning(f"Redis cache unavailable: {cache_exc}")

# Helpers

_NUM = r"[\d,\.]+"  # permissive numeric token (e.g., 32,123.4)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _read_pdf_text(path: str, max_pages: Optional[int] = None) -> tuple[str, int]:
    """
    Read up to max_pages of a PDF into a single text blob.
    If max_pages is None, read all pages.
    Returns (text, total_pages_scanned).
    """
    reader = PdfReader(path)
    total = len(reader.pages)
    upto = min(total, max_pages) if max_pages else total
    out: list[str] = []
    for i in range(upto):
        try:
            out.append(reader.pages[i].extract_text() or "")
        except Exception:
            out.append("")
    return "\n".join(out), upto


def _find(pattern: str, text: str) -> Optional[str]:
    """
    Regex search with IGNORECASE|DOTALL.
    If there are capture groups, return the last non-None group; otherwise full match.
    """
    m = re.search(pattern, text, flags=re.IGNORECASE | re.DOTALL)
    if not m:
        return None
    groups = [g for g in m.groups() if g is not None]
    return (groups[-1] if groups else m.group(0)).strip()


def _load_cache_entry(key: str) -> Optional[dict]:
    if not _cache:
        return None
    try:
        raw = _cache.get(key)
        return json.loads(raw) if raw else None
    except Exception as exc:
        logger.warning(f"Cache read failed for {key}: {exc}")
        return None


def _store_cache_entry(key: str, payload: dict) -> None:
    if not _cache:
        return
    try:
        _cache.setex(key, CACHE_TTL_SECONDS, json.dumps(payload))
    except Exception as exc:
        logger.warning(f"Cache write failed for {key}: {exc}")


# Normalization helpers (machine-readable KPIs)

def _money_to_float_millions(s: Optional[str]) -> Optional[float]:
    """
    Parse '$22.5B', '36,782', '(1.2B)', '4.1%', '$0.1B', '$2,500M', '250K'
    Return value in *millions*.
    If it's a percentage (endswith '%'), return numeric percent (not scaled).
    """
    if not s or not isinstance(s, str):
        return None
    t = s.strip()

    # Percent case → return percent number (e.g., '4.1%') -> 4.1
    if t.endswith("%"):
        try:
            return float(t[:-1].replace(",", "").strip())
        except Exception:
            return None

    neg = False
    if t.startswith("(") and t.endswith(")"):
        neg = True
        t = t[1:-1].strip()

    # Remove currency symbols and commas
    t = (
        t.replace("$", "")
         .replace("€", "")
         .replace("₹", "")
         .replace(",", "")
         .strip()
    )

    mult = 1.0
    tl = t.lower()
    if tl.endswith("b"):
        mult = 1_000.0   # billions → millions
        t = t[:-1]
    elif tl.endswith("m"):
        mult = 1.0       # millions → millions
        t = t[:-1]
    elif tl.endswith("k"):
        mult = 0.001     # thousands → millions
        t = t[:-1]

    try:
        val = float(t) * mult
        return -val if neg else val
    except Exception:
        return None


def _infer_period(text: str) -> Optional[str]:
    """
    Heuristic: look for 'Q[1-4] 2025' or 'Q[1-4]’25' or 'Q[1-4] 25'.
    """
    m = re.search(r"\b(Q[1-4])\s*[’']?\s*(20\d{2}|\d{2})\b", text, flags=re.IGNORECASE)
    if not m:
        return None
    q, y = m.group(1).upper(), m.group(2)
    y = ("20" + y) if len(y) == 2 else y
    return f"{q} {y}"


def _infer_currency(text: str) -> Optional[str]:
    """Look for USD/$ hints; else None."""
    if re.search(r"\bUSD\b|\$", text, flags=re.IGNORECASE):
        return "USD"
    return None


# Canonical keys we want to provide downstream
_CANON_KEYS = {
    "total_revenue": [
        "total_revenue", "total_revenues", "revenue", "revenues",
        "q2_2025_total_revenues_usd_millions",
    ],
    "income_from_operations": [
        "income_from_operations", "operating_income", "op_income",
        "q2_2025_income_from_operations_usd_millions",
    ],
    "net_income": [
        "net_income", "net_profit",
        "q2_2025_net_income_usd_millions",
    ],
    "cash_and_investments": [
        "cash_and_investments", "cash_plus_investments", "cash_equivalents",
        "q2_2025_cash_plus_investments_usd_millions",
    ],
    "operating_margin_pct": [
        "operating_margin_pct", "operating_margin", "op_margin",
        "q2_2025_operating_margin_percent",
    ],
}

# Map common Gemini/slide labels → canonical KPI keys
_CANON_FROM_LABEL = {
    "Total revenue": "total_revenue",
    "GAAP operating income": "income_from_operations",
    "Operating income": "income_from_operations",
    "GAAP net income": "net_income",
    "Net income": "net_income",
    "Cash and investments": "cash_and_investments",
    "Operating margin": "operating_margin_pct",
    # extras we might keep if present (not required by canon)
    "Free cash flow": "free_cash_flow",
    "Operating cash flow": "operating_cash_flow",
}


def _pick_first(mapping: dict, keys: list[str]) -> Optional[str]:
    for k in keys:
        if k in mapping and mapping[k] is not None:
            return mapping[k]
    return None


def _normalize_result(raw_text: str,
                      llm_report: Optional[dict],
                      regex_headline: Optional[dict]) -> dict:
    """
    Merge from LLM report (preferred) + regex headline (fallback),
    then convert to canonical numeric KPIs.
    - Reads report.kpis (ideal)
    - Also reads report.key_metrics (label → value) and maps labels → canon
    - Parses amounts to floats in *millions* (percent stays as numeric percent)
    """
    llm_kpis: dict = {}

    if isinstance(llm_report, dict):
        # 1) Direct machine keys, if the model returned them
        if isinstance(llm_report.get("kpis"), dict):
            llm_kpis.update(llm_report["kpis"])

        # 2) Key metrics with human labels (e.g., "Total revenue": "$22.5B")
        km = llm_report.get("key_metrics")
        if isinstance(km, dict):
            for label, val in km.items():
                canon = _CANON_FROM_LABEL.get(label)
                if canon and canon not in llm_kpis:
                    llm_kpis[canon] = val  # keep raw; parse later

        # 3) Flat numeric fields as last resort
        for k, v in llm_report.items():
            if k not in llm_kpis and isinstance(v, (int, float, str)):
                llm_kpis[k] = v

    headline = regex_headline or {}

    # Canonical numeric dict
    kpis: dict[str, Optional[float]] = {}
    for canon, aliases in _CANON_KEYS.items():
        src_val = _pick_first(llm_kpis, aliases)
        if src_val is None:
            src_val = _pick_first(headline, aliases)
        # parse to float (in millions / or percent for margin)
        kpis[canon] = _money_to_float_millions(
            src_val if isinstance(src_val, str) else (str(src_val) if src_val is not None else None)
        )

    # Period & currency
    period = None
    currency = None
    if isinstance(llm_report, dict):
        period = llm_report.get("period") or period
        currency = llm_report.get("currency") or currency

    period = period or _infer_period(raw_text)
    currency = currency or _infer_currency(raw_text) or "USD"

    return {
        "period": period,
        "currency": currency,
        "kpis": kpis,   # floats; operating_margin_pct is numeric percent
        "units": "millions (where applicable)",
        "source": "llm_first_then_regex",
    }


# -----------------------
# RQ Job entrypoint
# -----------------------

def analysis_job(document_id: str, kind: str) -> dict:
    """
    Worker job:
      1) Locate latest queued Analysis for (document_id, kind)
      2) Mark running
      3) LLM-first summary; regex fallback
      4) Normalize KPIs
      5) Mark done (or failed)
    Returns {"ok": True, "analysis_id": "..."} on success.
    """
    db: Session = SessionLocal()
    a: Optional[Analysis] = None

    # Validate UUID early
    try:
        doc_uuid = UUID(document_id)
    except Exception:
        db.close()
        raise RuntimeError(f"Invalid document_id: {document_id}")

    try:
        # 1) Fetch document
        doc = db.get(Document, doc_uuid)
        if not doc:
            raise RuntimeError(f"Document {document_id} not found in DB")

        # 2) Latest analysis row for this doc/kind (created as 'queued' by API)
        a = db.scalars(
            select(Analysis)
            .where(Analysis.document_id == doc.id, Analysis.kind == kind)
            .order_by(Analysis.created_at.desc())
        ).first()
        if not a:
            raise RuntimeError(f"No queued analysis for doc={document_id}, kind={kind}")

        # 3) Mark as running
        a.status = "running"  # allowed: queued|running|done|failed
        a.error = None
        a.finished_at = None
        db.flush()

        cache_key = f"analysis:{doc.sha256}:{kind}"
        cached_payload = _load_cache_entry(cache_key) if cache_key else None
        cache_hit = bool(cached_payload)
        result: Optional[dict] = None
        metrics_llm: Optional[dict] = None
        cached_metrics: dict = {}
        raw = ""
        pages_scanned = 0

        if cache_hit:
            result = cached_payload.get("result")
            cached_metrics = cached_payload.get("metrics") or {}
            pages_scanned = cached_metrics.get("pages_scanned", 0)
        else:
            raw, pages_scanned = _read_pdf_text(doc.storage_uri, max_pages=None)
            use_llm = os.getenv("USE_LLM", "0").lower() in ("1", "true", "yes")
            if use_llm:
                try:
                    report = pipeline.summarize_financial(raw)
                    metrics_llm = {
                        "provider": os.getenv("LLM_PROVIDER", "gemini"),
                        "model": os.getenv("LLM_MODEL", "gemini-2.0-flash"),
                        "prompt_chars": min(len(raw), 6000),
                        "output_chars": len(json.dumps(report, ensure_ascii=False)),
                    }
                    result = {
                        "document_id": str(doc.id),
                        "kind": kind,
                        "original_name": doc.original_name,
                        "mime": doc.mime,
                        "size_bytes": doc.size_bytes,
                        "sha256": doc.sha256,
                        "storage_uri": doc.storage_uri,
                        "mode": "llm",
                        "report": report,
                        "summary_text": report.get("executive_summary") if isinstance(report, dict) else None,
                        "notes": "LLM-structured summary produced and schema-validated.",
                    }
                except Exception as e:
                    logger.warning(f"LLM call failed; falling back to regex: {e}")

            if result is None:
                total_rev_q225   = _find(r"Total revenues\s+" + _NUM + r"\s+" + _NUM + r"\s+" + _NUM + r"\s+" + _NUM + r"\s+(" + _NUM + r")", raw)
                op_income_q225   = _find(r"Income from operations\s+" + _NUM + r"\s+" + _NUM + r"\s+" + _NUM + r"\s+" + _NUM + r"\s+(" + _NUM + r")", raw)
                net_income_q225  = _find(r"Net income attributable to common stockholders .*?\s+" + _NUM + r"\s+" + _NUM + r"\s+" + _NUM + r"\s+" + _NUM + r"\s+(" + _NUM + r")", raw)
                cash_invest_q225 = _find(r"Cash, cash equivalents and investments\s+" + _NUM + r"\s+" + _NUM + r"\s+" + _NUM + r"\s+" + _NUM + r"\s+(" + _NUM + r")", raw)
                oper_margin_q225 = _find(r"Operating margin\s+" + _NUM + r"%\s+" + _NUM + r"%\s+" + _NUM + r"%\s+" + _NUM + r"%\s+(" + _NUM + r")%", raw)

                result = {
                    "document_id": str(doc.id),
                    "kind": kind,
                    "original_name": doc.original_name,
                    "mime": doc.mime,
                    "size_bytes": doc.size_bytes,
                    "sha256": doc.sha256,
                    "storage_uri": doc.storage_uri,
                    "mode": "regex" if not use_llm else "regex_fallback",
                    "summary": "Parsed headline metrics from the uploaded PDF (best-effort).",
                    "headline": {
                        "q2_2025_total_revenues_usd_millions": total_rev_q225,
                        "q2_2025_income_from_operations_usd_millions": op_income_q225,
                        "q2_2025_net_income_usd_millions": net_income_q225,
                        "q2_2025_cash_plus_investments_usd_millions": cash_invest_q225,
                        "q2_2025_operating_margin_percent": oper_margin_q225,
                    },
                    "notes": "Regex extraction on first pages; if a value is null, the pattern didn't match.",
                }

        # ---------- normalization (attach machine-readable KPIs) ----------
        llm_report = None
        if isinstance(result, dict):
            llm_report = result.get("report") if "report" in result else None
        headline = result.get("headline") if isinstance(result, dict) else None
        normalized = _normalize_result("" if cache_hit else raw, llm_report, headline)
        if isinstance(result, dict):
            result["normalized"] = normalized

        # ---------- finalize ----------
        a.status = "done"
        a.result = result
        a.metrics = {
            "pages_scanned": pages_scanned,
            "chars_examined": len(raw) if not cache_hit else cached_metrics.get("chars_examined", 0),
            "llm": metrics_llm,
            "normalized": True,
            "cache_hit": cache_hit,
        }
        a.finished_at = _utcnow()
        db.commit()

        if not cache_hit and cache_key and result:
            _store_cache_entry(cache_key, {"result": result, "metrics": a.metrics})

        return {"ok": True, "analysis_id": str(a.id), "cache_hit": cache_hit}

    except Exception as e:
        logger.exception(f"analysis_job failed: {e}")
        try:
            db.rollback()
            if a is None:
                a = db.scalars(
                    select(Analysis)
                    .where(Analysis.document_id == doc_uuid, Analysis.kind == kind)
                    .order_by(Analysis.created_at.desc())
                ).first()
            if a is not None:
                a.status = "failed"
                a.error = str(e)[:500]
                a.finished_at = _utcnow()
                db.commit()
        except Exception:
            pass
        raise
    finally:
        db.close()
