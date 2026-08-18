# Testing Patterns

**Analysis Date:** 2026-08-18

## Test Framework

**Runner:**
- Python tests use the standard-library `unittest` runner; no pytest configuration is detected.
- Browser testing uses Playwright from `frontend/e2e.mjs`.
- Config: no Python test config; Vite config is `frontend/vite.config.js`.

**Assertion Library:**
- Python uses `unittest.TestCase.assert*` methods.
- Playwright uses locator waits and explicit `throw new Error(...)` checks.

**Run Commands:**
```bash
python -m unittest discover -s tests
cd frontend && npm run build
cd frontend && npm run e2e
```

## Test File Organization

**Location:**
- Backend tests are separate from implementation under `tests/backend/`.
- Frontend E2E is a single script at `frontend/e2e.mjs`.

**Naming:**
- Python files use `test_*.py`; classes end in `Tests`.
- Browser test uses the executable `e2e.mjs` name.

**Structure:**
```text
tests/backend/test_rule_engine.py
tests/backend/test_review.py
frontend/e2e.mjs
```

## Test Structure

**Suite Organization:**
```python
class RuleEngineTests(unittest.TestCase):
    def test_malformed_rule_inputs_never_raise_or_pass(self) -> None:
        self.assertEqual(run_rule("range", {"min": 1}, "not-a-number"), "review_required")
```

**Patterns:**
- Use focused test methods with descriptive behavior names.
- Use `tempfile.TemporaryDirectory()` for pipeline filesystem isolation.
- Generate minimal in-memory PDFs with PyMuPDF in `tests/backend/test_review.py`.
- Close documents explicitly and assert both status and evidence metadata.

## Mocking

**Framework:** Standard-library fakes/classes; no mock library configuration is detected.

**Patterns:**
```python
class FakeCodex:
    def complete_json(self, prompt: str, jpeg: bytes, label: str) -> dict:
        return {"role": "general", "observations": [...]}
```

**What to Mock:**
- Substitute the external Codex client with a small fake implementing `complete_json` and `complete_text_json`, as in `tests/backend/test_review.py`.
- Use fake agent responses to test extraction normalization and pipeline aggregation deterministically.

**What NOT to Mock:**
- Keep rule functions, matrix execution, PDF parsing, and status precedence real.
- Do not require live customer PDFs or network model calls for unit tests.

## Fixtures and Factories

**Test Data:**
```python
def make_pdf(path: Path) -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Technical Specification Drawing No. : GA-001")
    document.save(path)
```

**Location:**
- Fixtures are local helpers in `tests/backend/test_review.py`; no shared fixture directory is detected.

## Coverage

**Requirements:** No coverage target or coverage configuration is enforced.

**View Coverage:** Not detected.

## Test Types

**Unit Tests:**
- `tests/backend/test_rule_engine.py` covers six rule types, malformed inputs, matrix contracts, and schemas.
- `tests/backend/test_review.py` covers PDF validation/extraction, role assignment, pipeline results, evidence, and conservative statuses.

**Integration Tests:**
- The pipeline test exercises PDF generation, fake model calls, extraction, rule evaluation, and summary assembly together.

**E2E Tests:**
- `frontend/e2e.mjs` starts Vite, intercepts `/api/**` with Playwright routes, uploads a PDF, and verifies scope grouping, all six statuses, evidence details, requirements submission, and disposition updates.

## Common Patterns

**Async Testing:**
```javascript
await page.getByRole("button", { name: "上传并开始审图" }).click();
await page.getByRole("button", { name: "全部 40" }).waitFor();
```

**Error Testing:**
- Assert explicit domain statuses (`review_required`, `extraction_failed`, `finding`) rather than only exceptions.
- E2E failures throw `Error`; page errors are collected through `page.on("pageerror", ...)` and checked at the end.

---

*Testing analysis: 2026-08-18*
