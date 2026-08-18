# Codebase Structure

**Analysis Date:** 2026-08-18

## Directory Layout

```text
zhongji-v2/
├── backend/              # FastAPI API and review pipeline
├── frontend/             # Vite/React browser client
├── tests/backend/        # pytest tests for backend rules and review flow
├── requirements.txt      # Python dependencies
├── README.md             # local project usage
└── data/                 # runtime review artifacts (ignored/local)
```

## Directory Purposes

**`backend/`:** Python package. `app.py` is the HTTP entry point; `review.py` is orchestration; `checks.py`, `matrix_engine.py`, `rule_engine.py`, and `review_rules.py` implement evaluation; `codex_cli.py` and `prompts.py` integrate visual extraction.

**`frontend/`:** Vite app. `src/App.jsx` owns the review UI and API calls; `src/main.jsx` bootstraps React; `src/styles.css` contains presentation; `e2e.mjs` is a lightweight browser check.

**`tests/backend/`:** Separate pytest modules, currently `test_review.py` and `test_rule_engine.py`.

## Key File Locations

**Entry Points:**
- `backend/app.py`: FastAPI `app` and all `/api` routes.
- `frontend/src/main.jsx`: React bootstrap.

**Configuration:**
- `requirements.txt`: Python runtime dependencies.
- `frontend/package.json`: frontend scripts/dependencies.
- `frontend/vite.config.js`: Vite configuration.

**Core Logic:**
- `backend/review.py`: PDF lifecycle and pipeline.
- `backend/review_rules.py`: check evaluation and result shaping.
- `backend/checks.py`: checklist catalog and matrix metadata.
- `backend/rule_engine.py`: generic comparisons.

**Testing:**
- `tests/backend/test_review.py`: pipeline/API-adjacent review behavior.
- `tests/backend/test_rule_engine.py`: deterministic rule behavior.
- `frontend/e2e.mjs`: browser-level smoke path.

## Naming Conventions

**Files:** Python modules use lowercase snake_case; React entry/component code is currently in `App.jsx` and `main.jsx`; tests use `test_*.py`.

**Directories:** lowercase functional directories (`backend`, `frontend`, `tests/backend`); runtime review folders are UUID-like review IDs.

## Where to Add New Code

**New API endpoint:** Add the route and request model in `backend/app.py`; keep orchestration in `backend/review.py` or a focused module.

**New check:** Add the catalog entry and matrix definition in `backend/checks.py`; use `backend/rule_engine.py` for generic comparison and `backend/review_rules.py` only for project-specific logic. Add a focused test under `tests/backend/`.

**New extraction fact:** Add local text parsing to `backend/review.py` or role-specific model parsing to `_extract_page`; update prompts in `backend/prompts.py` when the model contract changes.

**Frontend feature:** Extend `frontend/src/App.jsx` and styles in `frontend/src/styles.css`; preserve the existing API response normalization boundary.

## Special Directories

**`data/`:** Local runtime PDFs, metadata, job state, and result JSON. Generated, ignored, and must not be committed.

**`frontend/dist/` and `frontend/node_modules/`:** Generated build/dependency output. Not source locations and should not be edited manually.

---

*Structure analysis: 2026-08-18*
