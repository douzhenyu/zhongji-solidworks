<!-- GSD:project-start source:PROJECT.md -->

## Project

**中集 PDF 智能审图后端规则引擎重构**

这是一个面向工程师的单份 PDF 智能审图 POC：说明书使用文字层提取，7 类图纸按页交给 VLM 提取客观事实，本地确定性规则生成 40 项审查结果和对象级证据。本项目将按“检查矩阵定义比什么、6 类通用规则定义怎么比、项目特定规则承载工程逻辑”的方式对现有后端进行等价重构。

**Core Value:** 每一条自动审查结论都必须来自可追溯的事实和确定性规则，证据不足时绝不判定为通过。

### Constraints

- **架构**: 必须按参考文档建立 schemas/extractors/normalizers/rules/project_rules/checks/engine 分层 — 用户明确选择该结构
- **判定边界**: VLM 只回答“看到了什么”，Normalizer/Fact Engine 处理表达，Rule Engine 负责“是否符合” — 防止 Prompt 隐藏业务判定
- **保守状态**: 缺少依据、提取失败、空间关系不明或不适用必须保持独立状态，不得合并为 PASS
- **兼容性**: 不改变现有 HTTP 接口、前端消费结构、检查 ID 和人工处置流程 — 重构应对当前用户透明
- **验证**: 使用 `.venv/bin/python` 运行自动化测试，并对真实 PDF 进行回归 — 仅合成 fixture 不足以证明工程结论未漂移
- **范围**: 只有 20GP 和中集通用规则进入 v1 — 未经验证的箱型/客户配置不提前脚手架化

<!-- GSD:project-end -->

<!-- GSD:stack-start source:codebase/STACK.md -->

## Technology Stack

## Languages

- Python 3 (backend API, PDF extraction, review/rule pipeline) — `backend/*.py`
- JavaScript/JSX (React frontend and browser smoke test) — `frontend/src/`, `frontend/e2e.mjs`

## Runtime

- Python virtual environment, started with Uvicorn — `.venv/`, `README.md`
- Node.js/npm for frontend development and build — `frontend/package.json`
- `uv`/pip-compatible installation for Python — `requirements.txt`
- npm — `frontend/package-lock.json`

## Frameworks

- FastAPI — HTTP API and upload handling in `backend/app.py`
- React 19 — browser UI in `frontend/src/App.jsx`
- Vite 7 — frontend dev server and production bundling in `frontend/vite.config.js`
- Python `unittest` — `tests/backend/`
- Playwright — frontend end-to-end test in `frontend/e2e.mjs`

## Key Dependencies

- `PyMuPDF` — PDF validation, text extraction, rendering and bounding boxes in `backend/review.py`
- `python-multipart` — multipart PDF/form uploads consumed by FastAPI in `backend/app.py`
- `pdfjs-dist` — client-side PDF display in `frontend/src/App.jsx`
- `uvicorn[standard]` — ASGI server
- `pydantic` (transitive through FastAPI) — request model validation in `backend/app.py`
- `playwright` — browser automation

## Configuration

- Environment variables are documented in `.env.example`; `.env` is local-only and must not be committed.
- Codex settings: `CODEX_CLI_BIN`, `CODEX_MODEL`, `CODEX_CLI_TIMEOUT_SECONDS`, `CODEX_MAX_WORKERS`.
- Review settings: `REVIEW_CONFIDENCE_THRESHOLD`, `REVIEW_DATA_DIR`.
- `frontend/vite.config.js` configures React and `/api` proxy.
- `frontend/package.json` defines `dev`, `build`, `preview`, and `e2e` scripts.

## Platform Requirements

- Python environment with dependencies from `requirements.txt`, Node/npm, and a locally authenticated `codex` CLI.
- No production deployment target is detected; the repository documents localhost Uvicorn plus Vite.

<!-- GSD:stack-end -->

<!-- GSD:conventions-start source:CONVENTIONS.md -->

## Conventions

## Naming Patterns

- Python modules use lowercase snake_case, e.g. `backend/review_rules.py` and `backend/matrix_engine.py`.
- React entry files use lowercase names, e.g. `frontend/src/main.jsx` and `frontend/src/App.jsx`.
- Python functions use snake_case (`validate_pdf`, `execute_matrix_rule`); private helpers begin with `_`.
- JavaScript functions use camelCase (`waitForServer`) and event handlers follow the same style.
- Python locals and parameters use snake_case; constants are uppercase (`MAX_PDF_BYTES`, `CHECKS`).
- React state and local variables use camelCase.
- Python uses built-in generics and return annotations (`dict[str, Any]`, `list[dict]`) with `from __future__ import annotations`.
- API request models are Pydantic classes such as `DispositionUpdate` in `backend/app.py`.

## Code Style

- No formatter configuration is detected. Match the existing four-space Python indentation and compact standard-library imports.
- Keep frontend JavaScript in the existing semicolon-terminated style and use JSX components in `frontend/src/App.jsx`.
- No lint configuration or enforced lint command is detected.

## Import Organization

- Not detected. Backend modules use relative imports; frontend imports use relative paths.

## Error Handling

- API boundaries convert invalid input into `HTTPException` in `backend/app.py`.
- Parsers catch expected filesystem, JSON, and PDF library errors and return explicit failure states.
- Rule functions return domain statuses such as `pass`, `finding`, `review_required`, and `extraction_failed`; do not turn missing evidence into pass.
- Unsupported rule types and invalid pipeline inputs raise `ValueError` with actionable messages.

## Logging

- Errors are retained in job JSON (`error=str(exc)`) in `backend/app.py`.
- The frontend E2E script reports one success line and fails through thrown errors.

## Comments

- Comment on non-obvious engineering boundaries and extraction heuristics, as in `backend/review.py`.
- Keep comments focused on why a rule or normalization constraint exists.
- Not detected. Python type annotations provide the primary inline contract.

## Function Design

## Module Design

<!-- GSD:conventions-end -->

<!-- GSD:architecture-start source:ARCHITECTURE.md -->

## Architecture

## System Overview

```text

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

- Specification pages are parsed locally; drawing pages are rendered and sent one page per model call, concurrently.
- Model output is filtered by check/role and normalized into facts before rules run.
- Missing or unreliable evidence produces explicit blocked statuses rather than PASS.
- There is no database or message queue; `JOBS` and filesystem JSON are the state store.

## Layers

- Purpose: expose review operations and persist jobs/results.
- Location: `backend/app.py`
- Depends on: `ReviewPipeline`, FastAPI, filesystem.
- Purpose: validate/inspect PDFs, extract specification text facts, obtain page observations.
- Location: `backend/review.py`, `backend/codex_cli.py`
- Depends on: PyMuPDF, Codex CLI, `backend/prompts.py`.
- Purpose: map facts to the checklist and calculate statuses/evidence.
- Location: `backend/review_rules.py`, `backend/matrix_engine.py`, `backend/rule_engine.py`, `backend/checks.py`
- Depends on factual extraction only; custom engineering logic remains in `review_rules.py`.
- Purpose: provide upload/history/review UI and render PDF evidence.
- Location: `frontend/src/App.jsx`, `frontend/src/styles.css`
- Depends on API JSON and browser PDF.js dependency.

## Data Flow

### Primary Request Path

## Key Abstractions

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

### In-process job registry

## Error Handling

## Cross-Cutting Concerns

<!-- GSD:architecture-end -->

<!-- GSD:skills-start source:skills/ -->

## Project Skills

No project skills found. Add skills to any of: `.claude/skills/`, `.agents/skills/`, `.cursor/skills/`, `.github/skills/`, or `.codex/skills/` with a `SKILL.md` index file.
<!-- GSD:skills-end -->

<!-- GSD:workflow-start source:GSD defaults -->

## GSD Workflow Enforcement

Before using Edit, Write, or other file-changing tools, start work through a GSD command so planning artifacts and execution context stay in sync.

Use these entry points:

- `/gsd-quick` for small fixes, doc updates, and ad-hoc tasks
- `/gsd-debug` for investigation and bug fixing
- `/gsd-execute-phase` for planned phase work

Do not make direct repo edits outside a GSD workflow unless the user explicitly asks to bypass it.
<!-- GSD:workflow-end -->

<!-- GSD:profile-start -->

## Developer Profile

> Profile not yet configured. Run `/gsd-profile-user` to generate your developer profile.
> This section is managed by `generate-claude-profile` -- do not edit manually.
<!-- GSD:profile-end -->
