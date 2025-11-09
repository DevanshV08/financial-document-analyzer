from __future__ import annotations

from typing import List, Dict, Optional
from pydantic import BaseModel, Field


class RiskItem(BaseModel):
    item: str = Field(min_length=1)
    evidence: Optional[str] = None
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)


class FinancialReport(BaseModel):
    company: Optional[str] = None
    period: Optional[str] = None
    key_points: List[str] = Field(default_factory=list)
    key_metrics: Dict[str, str] = Field(default_factory=dict)
    risks: List[RiskItem] = Field(default_factory=list)
    caveats: List[str] = Field(default_factory=list)
