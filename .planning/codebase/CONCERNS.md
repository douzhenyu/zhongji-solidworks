# Codebase Concerns

**Analysis Date:** 2026-08-18

## Tech Debt

**Rule migration is incomplete:**
- Issue: The 40-item checklist is centralized in `backend/checks.py`, but only six checks use the matrix engine; the remaining project logic is concentrated in a 776-line evaluator.
- Files: `backend/checks.py`, `backend/matrix_engine.py`, `backend/review_rules.py`
- Impact: Adding or changing a check requires navigating two execution models and increases the chance of inconsistent missing-evidence semantics.
- Fix approach: Migrate one check at a time behind the existing `CHECKS` contract; retain project-specific functions where a generic rule cannot express the engineering relationship.

**Process-local job storage:**
- Issue: Jobs are held in the module-level `JOBS` dictionary and executed with FastAPI `BackgroundTasks`.
- Files: `backend/app.py`
- Impact: A restart loses in-memory status, multiple workers do not share state, and a long review occupies the API process.
- Fix approach: Keep the filesystem as the source of truth first; add a durable worker/queue only when deployment needs retries or multiple workers.

## Known Bugs

**Unvalidated review identifiers:**
- Symptoms: Path-based endpoints concatenate the user-controlled `review_id` directly with `DATA_DIR`.
- Files: `backend/app.py`
- Trigger: Supplying traversal-like identifiers to `/api/reviews/{review_id}/pdf`, `/results`, or disposition routes.
- Workaround: The UI only uses generated UUIDs; the API should enforce a hex UUID shape and resolve paths beneath `DATA_DIR`.

**Concurrent result overwrite:**
- Symptoms: A disposition update can race with result creation or another update because `result.json` reads/writes are outside `LOCK`.
- Files: `backend/app.py`
- Trigger: Two PATCH requests or a PATCH arriving while a review is finishing.
- Workaround: None; serialize result updates or use an atomic compare-and-replace strategy.

## Security Considerations

**Unauthenticated local API:**
- Risk: Anyone able to reach the service can upload PDFs, read stored PDFs/results, and alter finding dispositions.
- Files: `backend/app.py`, `frontend/src/App.jsx`
- Current mitigation: CORS is limited to two localhost origins and the documented server binds to `127.0.0.1`.
- Recommendations: Keep loopback binding as a hard deployment requirement; add authentication and authorization before exposing the API beyond one trusted workstation.

**Upload memory and disk exhaustion:**
- Risk: `UploadFile.read()` loads the entire request before the 5 MB check, and every accepted review is retained indefinitely.
- Files: `backend/app.py`, `backend/review.py`
- Current mitigation: `validate_pdf` enforces 5 MB and 30 pages after the read.
- Recommendations: Stream/count bytes at the boundary and add bounded retention or explicit cleanup before multi-user use.

## Performance Bottlenecks

**Parallel VLM extraction is memory-heavy:**
- Problem: All rendered JPEG page bytes are prepared before the thread pool starts, then up to seven CLI processes run concurrently.
- Files: `backend/review.py`, `backend/codex_cli.py`
- Cause: Full-page images and subprocess buffers are retained per prepared page.
- Improvement path: Bound workers by host capacity and render/submit pages incrementally if real PDFs show memory pressure.

**History performs repeated full-directory reads:**
- Problem: Each history request scans every data directory and parses metadata/results, then sorts using filesystem stats.
- Files: `backend/app.py`
- Cause: No index or pagination at storage level.
- Improvement path: Keep the current 50-item response for the POC; introduce an index only when retained review count makes scans measurable.

## Fragile Areas

**Template detection and text regexes:**
- Files: `backend/review.py`
- Why fragile: Page roles and specification facts depend on exact title markers and English/Chinese regex layouts; a valid layout variant can be rejected or produce missing facts.
- Safe modification: Add a real-PDF regression for every template variant and preserve explicit `extraction_failed`/`unreviewable` outcomes.
- Test coverage: Tests use synthetic PDFs and do not cover the full production template corpus.

**VLM output normalization boundary:**
- Files: `backend/review.py`, `backend/codex_cli.py`, `backend/matrix_engine.py`
- Why fragile: Schema validation constrains shape, while semantic attributes and role correctness are interpreted later; malformed-but-schema-valid facts can silently become incomplete evidence.
- Safe modification: Validate known check/attribute pairs at normalization and retain rejected facts as extraction diagnostics.
- Test coverage: Unknown-attribute behavior is tested, but provider error, malformed semantic values, and coordinate edge cases are limited.

## Scaling Limits

**Single-host, filesystem-only persistence:**
- Current capacity: Suitable for a small local POC with at most 30 pages and 5 MB per PDF.
- Limit: No cleanup, quotas, authentication, cross-process locking, or shared storage.
- Scaling path: Add durable job metadata and object storage/DB only when concurrent users or multi-process deployment is required.

## Dependencies at Risk

**External Codex CLI contract:**
- Risk: Review correctness and availability depend on the installed `codex` binary, login state, model selection, CLI flags, and structured-output behavior.
- Impact: A missing binary, timeout, or CLI schema change causes extraction failures for affected pages.
- Migration plan: Keep `CodexCliClient` as the boundary; add a version/availability check and a deterministic provider adapter only if deployment needs a pinned service.

## Missing Critical Features

**Operational lifecycle controls:**
- Problem: There is no cancellation, retry, cleanup, quota, or explicit retry API for failed/partial reviews.
- Blocks: Safe operation beyond one local user and predictable recovery from provider failures.

**Authorization and audit trail:**
- Problem: Disposition changes store only the latest value/comment and no actor or timestamp.
- Blocks: Traceable engineering sign-off and multi-user review governance.
- Files: `backend/app.py`, `frontend/src/App.jsx`

## Test Coverage Gaps

**HTTP boundary and storage behavior:**
- What's not tested: Upload limits, traversal resistance, restart behavior, concurrent PATCH requests, malformed persisted JSON, and API status codes.
- Files: `backend/app.py`, `tests/backend/`
- Risk: Security and data-integrity regressions can pass the current unit suite.
- Priority: High

**Production PDF and provider failures:**
- What's not tested: Real customer-template PDFs, corrupt/oversized streams, CLI timeout/non-zero exit, and multiple page-agent failures.
- Files: `backend/review.py`, `backend/codex_cli.py`, `tests/backend/test_review.py`
- Risk: Extraction status may drift from real operational behavior.
- Priority: High

**Frontend end-to-end error states:**
- What's not tested: Failed jobs, partial extraction, disposition conflicts, and evidence with invalid coordinates/pages.
- Files: `frontend/src/App.jsx`, `frontend/e2e.mjs`
- Risk: Backend uncertainty may be rendered as an unusable or misleading review flow.
- Priority: Medium

---

*Concerns audit: 2026-08-18*
