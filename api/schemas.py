from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict

from pydantic import BaseModel, Field, EmailStr


class UserRole(str, Enum):
    admin = "admin"
    analyst = "analyst"
    viewer = "viewer"


class DocumentStatus(str, Enum):
    uploaded = "uploaded"
    queued = "queued"
    processing = "processing"
    done = "done"
    failed = "failed"


class AnalysisKind(str, Enum):
    verification = "verification"
    financial_summary = "financial_summary"


class AnalysisStatus(str, Enum):
    queued = "queued"
    running = "running"
    done = "done"
    failed = "failed"


# Auth
class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


# Documents
class UserOut(BaseModel):
    id: uuid.UUID
    email: EmailStr
    role: UserRole
    created_at: datetime


class DocumentOut(BaseModel):
    id: uuid.UUID
    owner_id: uuid.UUID
    original_name: str
    mime: str
    size_bytes: int
    sha256: str
    storage_uri: str
    status: DocumentStatus
    created_at: datetime
    meta: Dict = Field(default_factory=dict)


class DocumentListOut(BaseModel):
    items: List[DocumentOut] = Field(default_factory=list)


# Analyses
class AnalysisOut(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    kind: AnalysisKind
    status: AnalysisStatus
    error: Optional[str] = None
    metrics: Dict = Field(default_factory=dict)
    result: Optional[Dict] = None
    created_at: datetime
    finished_at: Optional[datetime] = None


class AdminUserSummary(BaseModel):
    id: uuid.UUID
    email: EmailStr
    role: UserRole
    created_at: datetime
    document_count: int
    analysis_count: int
    last_document_at: Optional[datetime] = None
    last_analysis_at: Optional[datetime] = None


class AdminUserActivity(BaseModel):
    user: AdminUserSummary
    documents: List[DocumentOut]
    analyses: List[AnalysisOut]
