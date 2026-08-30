"""Multi-file VLM input regression tests (trademark vs general assembly).

Covers the TM-01/TM-04 defect: the worker must send BOTH the trademark drawing
and the referenced general assembly (000A22G1G) to the VLM, keep per-file
evidence anchoring (file_id), and force warning verdicts when a declared
comparison baseline is missing (spec sections 一/二/四).
"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.db import SessionLocal
from app.main import app
from app.models import Project, ProjectFile, RuleResult
from app.services import task_service
from app.services.rule_engine import build_context, rule_by_key
from app.services.vlm_client import VLMClient, VLMOutcome
from app.workers.worker import Runner, _apply_baseline_missing

DATA_DIR = Path("/Users/dou/work/zhongji_v4/api_json")
TM_PDF = DATA_DIR / "CIMC20GP_26A-00-页面.pdf"
GA_PDF = DATA_DIR / "000A22G1G_总装配_21A-00_api.pdf"


# ---------------------------------------------------------------- helpers


def _add_file(session, pid: str, file_id: str, kind: str, code: str, path: Path) -> None:  # noqa: ANN001
    session.add(
        ProjectFile(
            id=file_id,
            project_id=pid,
            kind=kind,
            code=code,
            path=str(path),
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            size_bytes=path.stat().st_size,
        )
    )


def _make_project(pid: str, *, tech_req: str, trademark: bool = True, ga: bool = False) -> str:
    session = SessionLocal()
    try:
        session.add(Project(id=pid, name=pid, customer_inputs={"tech_req": tech_req}))
        session.flush()
        task_service.ensure_rule_rows(session, pid)
        if trademark:
            _add_file(session, pid, f"{pid}-tm", "trademark", "trademark", TM_PDF)
        if ga:
            _add_file(session, pid, f"{pid}-ga", "pdf", "000A22G1G", GA_PDF)
        session.commit()
    finally:
        session.close()
    return pid


def _run_rule_row(pid: str, rule_key: str) -> RuleResult:
    session = SessionLocal()
    try:
        project = session.get(Project, pid)
        ctx = build_context(session, project)
        rule = rule_by_key(rule_key)
    finally:
        session.close()
    runner = Runner()
    asyncio.run(runner._run_vlm_rule(pid, rule, ctx))  # noqa: SLF001
    session = SessionLocal()
    try:
        return session.query(RuleResult).filter_by(project_id=pid, rule_key=rule_key).one()
    finally:
        session.close()


# ---------------------------------------------------------------- tests


def test_collect_vlm_files_gathers_all_dependencies() -> None:
    """TM-01 must collect trademark AND 000A22G1G; manual is never an image."""
    with TestClient(app):
        pid = _make_project("mfcoll", tech_req="外部颜色 RAL 9016", trademark=True, ga=True)
    session = SessionLocal()
    try:
        ctx = build_context(session, session.get(Project, pid))
    finally:
        session.close()
    files, missing = Runner._collect_vlm_files(rule_by_key("TM-01"), ctx)
    assert [f["label"] for f in files] == ["商标图", "总图 000A22G1G"]
    assert missing == []
    assert files[0]["path"].endswith("CIMC20GP_26A-00-页面.pdf")
    assert files[1]["path"].endswith("000A22G1G_总装配_21A-00_api.pdf")


def test_dry_run_mock_evidence_lists_both_files() -> None:
    """Spec test 1: dry-run TM-01 mock evidence names trademark AND assembly."""
    client = VLMClient(settings)
    outcome = asyncio.run(
        client.call_files(
            prompt_id="tm_four_views_vs_ga",
            rule_title="商标图四视图与总图一致性",
            files=[
                {"label": "商标图", "path": str(TM_PDF), "pages": [1], "file_id": "f-tm"},
                {"label": "总图 000A22G1G", "path": str(GA_PDF), "pages": [1], "file_id": "f-ga"},
            ],
        )
    )
    assert outcome.status == "done"
    assert len(outcome.evidence) == 2
    texts = " ".join(ev["text"] for ev in outcome.evidence)
    assert "CIMC20GP_26A-00-页面.pdf" in texts
    assert "000A22G1G_总装配_21A-00_api.pdf" in texts
    assert {ev["file_id"] for ev in outcome.evidence} == {"f-tm", "f-ga"}
    assert outcome.vlm_raw and outcome.vlm_raw.get("mock") is True


def test_tm01_with_both_files_carries_two_file_ids() -> None:
    """Happy path: evidence carries one anchored item per input file."""
    with TestClient(app):
        pid = _make_project("mffull", tech_req="外部颜色 RAL 9016", trademark=True, ga=True)
    row = _run_rule_row(pid, "TM-01")
    assert row.verdict in ("warning", "pass", "fail")
    assert len(row.evidence) == 2
    assert {ev["file_id"] for ev in row.evidence} == {f"{pid}-tm", f"{pid}-ga"}
    assert "未上传" not in (row.conclusion or "")


def test_tm01_missing_ga_forces_warning_and_review() -> None:
    """Spec test 2: assembly absent -> verdict warning, conclusion asks 人工复核."""
    with TestClient(app):
        pid = _make_project("mfnga", tech_req="外部颜色 RAL 9016", trademark=True, ga=False)
    row = _run_rule_row(pid, "TM-01")
    assert row.verdict == "warning"
    assert "总图 000A22G1G未上传" in (row.conclusion or "")
    assert "需人工复核" in (row.conclusion or "")
    assert row.vlm_raw is not None  # vlm_raw preserved, not swallowed


def test_tm03_empty_tech_req_forces_warning() -> None:
    """Spec test 3: tech_req empty -> verdict warning + 客户技术要求未提供."""
    with TestClient(app):
        pid = _make_project("mfnreq", tech_req="", trademark=True, ga=False)
    row = _run_rule_row(pid, "TM-03")
    assert row.verdict == "warning"
    assert "客户技术要求未提供" in (row.conclusion or "")
    assert "需人工复核" in (row.conclusion or "")


def test_tm03_with_tech_req_keeps_model_verdict() -> None:
    """Counterpart: non-empty tech_req must not trigger the forced-warning note."""
    with TestClient(app):
        pid = _make_project("mfreq", tech_req="客户 LOGO 印于门板右侧", trademark=True, ga=False)
    row = _run_rule_row(pid, "TM-03")
    assert "客户技术要求未提供" not in (row.conclusion or "")


def test_all_dependencies_missing_stays_skipped() -> None:
    """No files at all -> unchanged skipped verdict (regression guard)."""
    with TestClient(app):
        pid = _make_project("mfskip", tech_req="外部颜色 RAL 9016", trademark=False, ga=False)
    row = _run_rule_row(pid, "TM-01")
    assert row.verdict == "skipped"
    assert "跳过" in (row.conclusion or "")


def test_baseline_missing_overrides_pass_and_fail() -> None:
    """Unit: _apply_baseline_missing forces pass/fail -> warning, keeps vlm_raw."""
    rule = rule_by_key("TM-01")
    ctx = SimpleNamespace(inputs={"tech_req": "x"})
    for original in ("pass", "fail"):
        outcome = VLMOutcome(
            verdict=original,
            conclusion=f"模型原始结论（{original}）",
            vlm_raw={"verdict": original},
        )
        patched = _apply_baseline_missing(rule, outcome, ["000A22G1G"], ctx)
        assert patched.verdict == "warning", f"{original} must downgrade to warning"
        assert "总图 000A22G1G未上传" in patched.conclusion
        assert "需人工复核" in patched.conclusion
        assert f"原判定：模型原始结论（{original}）" in patched.conclusion
        assert patched.vlm_raw == {"verdict": original}


def test_tech_req_missing_override_unit() -> None:
    """Unit: TM-03 with empty tech_req downgrades pass -> warning (vlm_raw kept)."""
    rule = rule_by_key("TM-03")
    ctx = SimpleNamespace(inputs={"tech_req": ""})
    outcome = VLMOutcome(verdict="pass", conclusion="一致", vlm_raw={"verdict": "pass"})
    patched = _apply_baseline_missing(rule, outcome, [], ctx)
    assert patched.verdict == "warning"
    assert "客户技术要求未提供" in patched.conclusion
    assert patched.vlm_raw == {"verdict": "pass"}


def test_legacy_single_file_call_still_works() -> None:
    """Backward compatibility: old call() signature adapts onto multi-file path."""
    client = VLMClient(settings)
    outcome = asyncio.run(
        client.call(
            prompt_id="gen_sealant_notes",
            rule_title="打胶注释完整性检查",
            pdf_path=str(GA_PDF),
            pages=[1],
            file_id="f-legacy",
        )
    )
    assert outcome.status == "done"
    assert outcome.evidence and outcome.evidence[0]["file_id"] == "f-legacy"


def test_prompts_declare_two_images_for_tm01_and_tm04() -> None:
    from app.services.prompts import build_prompt

    for prompt_id in ("tm_four_views_vs_ga", "tm_weight_plate_value"):
        prompt = build_prompt(prompt_id, "规则标题", "基准")
        assert "第 1 张为商标图" in prompt
        assert "第 2 张为总图" in prompt
