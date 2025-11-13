# Financial Document Analyzer

Production-ready platform for uploading corporate filings, running AI and rule-based analyses, and sharing results across analyst, viewer, and admin roles. The stack couples FastAPI, PostgreSQL, Redis, RQ, and Vite/React with CrewAI plus Gemini for large-document reasoning.

## System Overview

| Layer        | Technologies                                                                    | Responsibilities                                                                                           |
|--------------|----------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------|
| API          | FastAPI, SQLAlchemy, Alembic, PyJWT, Passlib, Redis                              | Auth, RBAC, uploads, analysis queueing, Crew handoff, admin dashboards, caching                            |
| Worker       | RQ, Redis, pdfplumber, PyPDF2, Gemini pipeline, CrewAI                          | Pull jobs, extract text, run summarizers, persist metrics, maintain Redis cache                            |
| Storage      | PostgreSQL, filesystem (`STORAGE_DIR`), Redis                                    | Users, documents, analyses, audit logs, file blobs, job data                                               |
| Frontend     | Vite, React 19, Fetch API                                                        | Login, uploads, queue actions, live trackers, Crew insights, admin views                                   |

## Requirements

- Python 3.11.x
- Node.js 18.x (development) or 20.x (recommended for production builds)
- PostgreSQL 14+ with `pgcrypto`
- Redis 6+
- Gemini API key (needed when `USE_LLM=1`)

## Configuration

Create `.env` in the repo root (or copy `.env.example`) and set:

```
DB_URL=postgresql+psycopg://postgres:postgres@localhost:5433/finanalyzer
REDIS_URL=redis://localhost:6379/0
JWT_SECRET=<generate-a-random-string>
JWT_EXPIRES_MIN=60
STORAGE_DIR=./data/quarantine
SUMMARY_CACHE_TTL=86400
USE_LLM=1
LLM_PROVIDER=gemini
LLM_MODEL=gemini-2.0-flash
GEMINI_API_KEY=<your-key>
GEMINI_BASE=https://generativelanguage.googleapis.com
```

## Setup

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
cd frontend && npm install && cd ..
```

### Database preparation

```bash
psql "postgresql://postgres:postgres@localhost:5433/finanalyzer" -c "CREATE EXTENSION IF NOT EXISTS pgcrypto;"
psql "postgresql://postgres:postgres@localhost:5433/finanalyzer" -c "ALTER TABLE public.users ALTER COLUMN id SET DEFAULT gen_random_uuid();"
alembic upgrade head
```

### Redis

Start a Redis server locally (`redis-server`) before running the API or worker.

## Running the stack

Open three terminals (all from repo root and with the virtual environment activated):

Terminal 1 (API):
```bash
uvicorn api.app:app --reload
```

Terminal 2 (RQ worker):
```bash
python jobs/run_worker.py
```

Terminal 3 (Frontend):
```bash
cd frontend
npm run dev
```

The app is now available at `http://127.0.0.1:5173`. API docs live at `http://127.0.0.1:8000/docs`.

## Seeding accounts (optional)

```bash
.\.venv\Scripts\python.exe - <<'PY'
from api.deps import SessionLocal
from api.models import User
from api.security import hash_password
from sqlalchemy import select
PASSWORD = "changeme123"
USERS = [
    ("admin@example.com", "admin"),
    ("analyst@example.com", "analyst"),
    ("viewer@example.com", "viewer"),
]
with SessionLocal() as db:
    for email, role in USERS:
        if db.scalar(select(User).where(User.email == email)):
            continue
        db.add(User(email=email, role=role, pw_hash=hash_password(PASSWORD)))
    db.commit()
PY
```

The login role selector in the UI is informational; authentication relies solely on email and password.

## Usage Guide

1. Log in through the frontend with an existing account or create the first admin via `/auth/register`.
2. Upload a PDF from the “Your documents” card. Files deduplicate via SHA-256.
3. Queue an analysis to trigger the worker pipeline. Live status updates refresh every five seconds.
4. Run Crew on any stored document to see executive summaries, KPIs, risks, and the raw narrative output.
5. Admins access extra cards for user overview and per-user activity and can inspect document/analysis histories.

### Crew result layout

- Narrative view with inferred sections and bullet lists.
- Metrics grid built from structured JSON (`key_metrics`, `key_points`, `risks`, `caveats`).
- Collapsible raw-output drawer for auditing Crew responses.

## Key API Endpoints

| Endpoint | Description |
|----------|-------------|
| `POST /auth/register` | Creates first admin automatically; subsequent calls require an admin JWT. |
| `POST /auth/login` | Returns JWT with expiration info. |
| `GET /documents` | Lists user documents with metadata. |
| `POST /documents/upload` | Uploads a PDF (multipart field `f`). |
| `POST /analyses/enqueue` | Enqueues a document analysis job. |
| `GET /analyses/{id}` | Fetches analysis state/result. |
| `POST /crewai/analyze/by-id/{document_id}` | Runs Crew plus Gemini pipeline on stored file. |
| `GET /admin/users` | Admin-only summary of user activity. |
| `GET /admin/users/{id}` | Admin-only detail view of a selected user. |

## Troubleshooting

- Analyses stuck in “queued”: verify Redis is running and the worker process is active.
- Crew failures: worker logs will note stack traces; the API still attempts a structured summary fallback.
- Node.js warning about version: upgrade to Node 20 for smoother Vite builds when targeting production.
- UUID insert errors: ensure the `gen_random_uuid()` default was applied or supply UUIDs manually.
- Bcrypt warning on Windows (“trapped error reading bcrypt version”): Passlib quirk; hashing still succeeds.

## Future Enhancements

- Docker Compose for API, worker, Redis, PostgreSQL, and frontend in one command.
- Observability stack (OpenTelemetry collectors, metrics, distributed tracing).
- Automated tests (FastAPI integration tests plus React component tests).
- Export features for Crew summaries (PDF, CSV) and richer admin analytics.

## Repository Map

- `api/` – FastAPI routers, schemas, security, rate limiting, admin endpoints.
- `jobs/` – Worker entry point, job orchestration, caching helpers.
- `frontend/` – Vite/React application with pinned tracker UI and Crew dashboards.
- `tools/` – PDF helpers for the fallback pipeline.
- `agents.py`, `task.py` – CrewAI agent definitions.

Ensure any contributions keep to Python 3.11-compatible typing and run `pip freeze > requirements.txt` only after testing changes end-to-end.
