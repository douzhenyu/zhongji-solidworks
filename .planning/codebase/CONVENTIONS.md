# Coding Conventions

**Analysis Date:** 2026-08-18

## Naming Patterns

**Files:**
- Python modules use lowercase snake_case, e.g. `backend/review_rules.py` and `backend/matrix_engine.py`.
- React entry files use lowercase names, e.g. `frontend/src/main.jsx` and `frontend/src/App.jsx`.

**Functions:**
- Python functions use snake_case (`validate_pdf`, `execute_matrix_rule`); private helpers begin with `_`.
- JavaScript functions use camelCase (`waitForServer`) and event handlers follow the same style.

**Variables:**
- Python locals and parameters use snake_case; constants are uppercase (`MAX_PDF_BYTES`, `CHECKS`).
- React state and local variables use camelCase.

**Types:**
- Python uses built-in generics and return annotations (`dict[str, Any]`, `list[dict]`) with `from __future__ import annotations`.
- API request models are Pydantic classes such as `DispositionUpdate` in `backend/app.py`.

## Code Style

**Formatting:**
- No formatter configuration is detected. Match the existing four-space Python indentation and compact standard-library imports.
- Keep frontend JavaScript in the existing semicolon-terminated style and use JSX components in `frontend/src/App.jsx`.

**Linting:**
- No lint configuration or enforced lint command is detected.

## Import Organization

**Order:**
1. `from __future__` when needed.
2. Python standard-library imports.
3. Third-party imports (`fastapi`, `pymupdf`).
4. Relative application imports (`from .review ...`).

**Path Aliases:**
- Not detected. Backend modules use relative imports; frontend imports use relative paths.

## Error Handling

**Patterns:**
- API boundaries convert invalid input into `HTTPException` in `backend/app.py`.
- Parsers catch expected filesystem, JSON, and PDF library errors and return explicit failure states.
- Rule functions return domain statuses such as `pass`, `finding`, `review_required`, and `extraction_failed`; do not turn missing evidence into pass.
- Unsupported rule types and invalid pipeline inputs raise `ValueError` with actionable messages.

## Logging

**Framework:** No application logging framework is detected.

**Patterns:**
- Errors are retained in job JSON (`error=str(exc)`) in `backend/app.py`.
- The frontend E2E script reports one success line and fails through thrown errors.

## Comments

**When to Comment:**
- Comment on non-obvious engineering boundaries and extraction heuristics, as in `backend/review.py`.
- Keep comments focused on why a rule or normalization constraint exists.

**JSDoc/TSDoc:**
- Not detected. Python type annotations provide the primary inline contract.

## Function Design

**Size:** Keep pure rule helpers small (`backend/rule_engine.py`); extraction and pipeline orchestration are grouped in `backend/review.py`.

**Parameters:** Use keyword-only options for tolerances and formulas where ambiguity is possible (`equality_rule`, `derived_formula_rule`).

**Return Values:** Return typed dictionaries for API and extraction contracts, and status strings from individual rule functions. Preserve evidence and failure context in result dictionaries.

## Module Design

**Exports:** Modules expose plain functions/classes; no barrel files are used.

**Barrel Files:** Not applicable. `backend/__init__.py` is present but imports are direct.

---

*Convention analysis: 2026-08-18*
