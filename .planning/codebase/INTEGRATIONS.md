# External Integrations

**Analysis Date:** 2026-08-18

## APIs & External Services

**Local AI review:**
- OpenAI Codex CLI — structured page-fact and summary generation invoked by `backend/codex_cli.py`.
  - SDK/Client: subprocess invocation of the `codex` executable; no Python SDK.
  - Auth: local Codex CLI login; no API key is read by application code.

**Application API:**
- FastAPI JSON/multipart HTTP endpoints — `backend/app.py`.
  - Client: browser React app through Vite `/api` proxy in `frontend/vite.config.js`.
  - Auth: none detected.

## Data Storage

**Databases:**
- None. Jobs and results are JSON files under `REVIEW_DATA_DIR` in `backend/app.py`.

**File Storage:**
- Local filesystem only: each review stores `original.pdf`, `meta.json`, `job.json`, and `result.json` under `data/<review_id>/`.

**Caching:**
- In-memory process state only: `JOBS` and `LOCK` in `backend/app.py`; persisted job JSON allows basic reload.

## Authentication & Identity

**Auth Provider:**
- None for the HTTP API. Review IDs are UUIDs generated in `backend/app.py`; access is effectively bearer-by-URL.

## Monitoring & Observability

**Error Tracking:**
- None detected.

**Logs:**
- No application logging framework detected. FastAPI/Uvicorn and Codex subprocess stderr provide runtime diagnostics; job failures are stored in `job.json`.

## CI/CD & Deployment

**Hosting:**
- Localhost development only (`127.0.0.1:8000` API and `127.0.0.1:5173` frontend) as documented in `README.md`.

**CI Pipeline:**
- None detected. Verification is manual via Python unittest, Vite build, and Playwright e2e commands in `README.md`.

## Environment Configuration

**Required env vars:**
- Optional overrides are listed in `.env.example`: Codex executable/model/timeout, worker count, confidence threshold, and review data directory.

**Secrets location:**
- Codex CLI authentication is external to the repository. `.env` may exist locally; its contents are intentionally not inspected or documented.

## Webhooks & Callbacks

**Incoming:**
- None. Browser clients poll `GET /api/reviews/{review_id}` and fetch results in `backend/app.py`.

**Outgoing:**
- None from the application. `backend/codex_cli.py` launches the local Codex CLI as a child process.

---

*Integration audit: 2026-08-18*
