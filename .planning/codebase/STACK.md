# Technology Stack

**Analysis Date:** 2026-08-18

## Languages

**Primary:**
- Python 3 (backend API, PDF extraction, review/rule pipeline) — `backend/*.py`
- JavaScript/JSX (React frontend and browser smoke test) — `frontend/src/`, `frontend/e2e.mjs`

## Runtime

**Environment:**
- Python virtual environment, started with Uvicorn — `.venv/`, `README.md`
- Node.js/npm for frontend development and build — `frontend/package.json`

**Package Manager:**
- `uv`/pip-compatible installation for Python — `requirements.txt`
- npm — `frontend/package-lock.json`

## Frameworks

**Core:**
- FastAPI — HTTP API and upload handling in `backend/app.py`
- React 19 — browser UI in `frontend/src/App.jsx`
- Vite 7 — frontend dev server and production bundling in `frontend/vite.config.js`

**Testing:**
- Python `unittest` — `tests/backend/`
- Playwright — frontend end-to-end test in `frontend/e2e.mjs`

## Key Dependencies

**Critical:**
- `PyMuPDF` — PDF validation, text extraction, rendering and bounding boxes in `backend/review.py`
- `python-multipart` — multipart PDF/form uploads consumed by FastAPI in `backend/app.py`
- `pdfjs-dist` — client-side PDF display in `frontend/src/App.jsx`

**Infrastructure:**
- `uvicorn[standard]` — ASGI server
- `pydantic` (transitive through FastAPI) — request model validation in `backend/app.py`
- `playwright` — browser automation

## Configuration

**Environment:**
- Environment variables are documented in `.env.example`; `.env` is local-only and must not be committed.
- Codex settings: `CODEX_CLI_BIN`, `CODEX_MODEL`, `CODEX_CLI_TIMEOUT_SECONDS`, `CODEX_MAX_WORKERS`.
- Review settings: `REVIEW_CONFIDENCE_THRESHOLD`, `REVIEW_DATA_DIR`.

**Build:**
- `frontend/vite.config.js` configures React and `/api` proxy.
- `frontend/package.json` defines `dev`, `build`, `preview`, and `e2e` scripts.

## Platform Requirements

**Development:**
- Python environment with dependencies from `requirements.txt`, Node/npm, and a locally authenticated `codex` CLI.

**Production:**
- No production deployment target is detected; the repository documents localhost Uvicorn plus Vite.

---

*Stack analysis: 2026-08-18*
