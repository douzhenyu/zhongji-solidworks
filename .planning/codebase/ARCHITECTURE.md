<!-- refreshed: 2026-08-18 -->
# Architecture

**Analysis Date:** 2026-08-18

## System Overview

```text
React/Vite UI (`frontend/src/App.jsx`)
        │ HTTP /api
FastAPI transport + file jobs (`backend/app.py`)
        │ background task
ReviewPipeline (`backend/review.py`)
   ├─ PyMuPDF text/spec extraction
   ├─ Codex CLI page image extraction (`backend/codex_cli.py`)
   └─ facts → check evaluation (`backend/review_rules.py`)
             ├─ matrix definitions (`backend/checks.py`, `matrix_engine.py`)
             └─ six deterministic rules (`backend/rule_engine.py`)
        │ JSON files
Local review data (`data/<review_id>/`)
```

## Component Responsibilities

| Component | Responsibility | File |
|---|---|---|
| HTTP API/job store | Upload validation, job lifecycle, history, dispositions | `backend/app.py` |
| Pipeline | PDF inspection, text facts, page orchestration, summary | `backend/review.py` |
| Vision client | Calls Codex CLI and parses model JSON | `backend/codex_cli.py` |
| Prompt catalog | Page-role and summary prompts | `backend/prompts.py` |
| Check catalog | 40 checks, roles, matrix rule definitions | `backend/checks.py` |
| Rule engine | Equality, range, membership, presence, spatial, formula comparison | `backend/rule_engine.py` |
| Evaluation adapter | Combines facts, custom checks, matrix checks, evidence/statuses | `backend/review_rules.py` |
| Browser client | Upload, polling, result display, PDF canvas/evidence overlay | `frontend/src/App.jsx` |

## Pattern Overview

**Overall:** Single-process FastAPI application with an in-process background job and local JSON persistence; extraction/evaluation pipeline with factual observations separated from deterministic adjudication.

**Key Characteristics:**
- Specification pages are parsed locally; drawing pages are rendered and sent one page per model call, concurrently.
- Model output is filtered by check/role and normalized into facts before rules run.
- Missing or unreliable evidence produces explicit blocked statuses rather than PASS.
- There is no database or message queue; `JOBS` and filesystem JSON are the state store.

## Layers

**Transport and persistence:**
- Purpose: expose review operations and persist jobs/results.
- Location: `backend/app.py`
- Depends on: `ReviewPipeline`, FastAPI, filesystem.

**Extraction:**
- Purpose: validate/inspect PDFs, extract specification text facts, obtain page observations.
- Location: `backend/review.py`, `backend/codex_cli.py`
- Depends on: PyMuPDF, Codex CLI, `backend/prompts.py`.

**Adjudication:**
- Purpose: map facts to the checklist and calculate statuses/evidence.
- Location: `backend/review_rules.py`, `backend/matrix_engine.py`, `backend/rule_engine.py`, `backend/checks.py`
- Depends on factual extraction only; custom engineering logic remains in `review_rules.py`.

**Presentation:**
- Purpose: provide upload/history/review UI and render PDF evidence.
- Location: `frontend/src/App.jsx`, `frontend/src/styles.css`
- Depends on API JSON and browser PDF.js dependency.

## Data Flow

### Primary Request Path

1. `POST /api/reviews` validates bytes with `validate_pdf` and writes `original.pdf`, metadata, and `job.json` (`backend/app.py`).
2. FastAPI `BackgroundTasks` invokes `run_review`, which calls `ReviewPipeline.run` (`backend/app.py`, `backend/review.py`).
3. Pipeline inspects pages, extracts specification facts, renders drawing pages, and submits concurrent page calls through `CodexCliClient`.
4. `evaluate_checks` combines facts, roles, extraction errors, and parsed requirements; matrix rules route through `execute_matrix_rule` and `run_rule`.
5. Summary and canonical result JSON are written to `result.json`; the UI polls status/results and can PATCH finding dispositions.

**State Management:** Module-level `JOBS` is protected by `threading.Lock`; durable state is per-review JSON under `REVIEW_DATA_DIR` (default `data/`).

## Key Abstractions

**Fact:** A dictionary containing check, attribute, value/presence, confidence, page, role, source text, and normalized bbox, produced by `backend/review.py`.

**Check definition:** A dictionary in `backend/checks.py` describing roles, kind, severity, and optional expected/actual matrix sources.

**ReviewPipeline:** Orchestrates the complete single-PDF run; instantiate with an optional `CodexCliClient` for tests (`backend/review.py`).

## Entry Points

- `backend/app.py:app` — ASGI application; run with Uvicorn.
- `backend/review.py:ReviewPipeline.run` — programmatic review entry point.
- `frontend/src/main.jsx` — browser application bootstrap.

## Architectural Constraints

- **Threading:** FastAPI background task plus `ThreadPoolExecutor` for page extraction; shared in-memory job state uses one global lock.
- **Global state:** `backend/app.py` owns `JOBS`, `DATA_DIR`, and `LOCK`; multiple processes do not share live job state.
- **External dependency:** Real visual extraction requires the configured Codex CLI/provider.
- **Input boundary:** PDFs are limited to 5 MB/30 pages and must contain a text-layer specification followed by recognized drawing pages.

## Anti-Patterns

### Mixed custom and matrix adjudication

**What happens:** `backend/review_rules.py` contains both generic dispatch and project-specific engineering checks.
**Why it's wrong:** Shared semantics and special cases are harder to change independently.
**Do this instead:** Put reusable comparisons in `backend/checks.py`/`backend/rule_engine.py`; retain only genuinely project-specific logic in `review_rules.py`.

### In-process job registry

**What happens:** `backend/app.py` stores active jobs in module memory and writes JSON beside them.
**Why it's wrong:** Restart or multiple workers can lose queued state.
**Do this instead:** Keep the POC single-worker, or move job coordination to a durable queue/store when deployment requires it.

## Error Handling

**Strategy:** Validate at HTTP/PDF boundaries, catch per-page extraction failures, and encode blocked statuses in results.

**Patterns:** `HTTPException` for client errors; pipeline records page errors and continues other pages; malformed/unsupported model observations are filtered or downgraded.

## Cross-Cutting Concerns

**Logging:** Exceptions are persisted in job/result error fields; no structured logging framework detected.
**Validation:** Pydantic validates disposition payloads; explicit PDF and requirement limits live in `backend/app.py` and `backend/review.py`.
**Authentication:** Not detected; API is local-use oriented.

---

*Architecture analysis: 2026-08-18*
