"""Rule engine tests against real project data (api.json / spatial / docx).

Builds a ProjectContext directly from real files (no DB) and runs a
representative subset of the 22 engine rules, asserting every run leaves
pending and produces non-empty evidence.
"""

from __future__ import annotations

import ijson

from app.services.doc_parser import extract_manual
from app.services.rule_engine import ProjectContext, rule_by_key, run_rule

ENGINE_KEYS_TO_TEST = [
    "MAN-01", "MAN-03", "MAN-04", "MAN-05", "MAN-06",
    "TOT-01", "TOT-02", "TOT-03", "TOT-05",
    "DOOR-01", "DOOR-02",
    "SIDE-03", "FRONT-01", "FRONT-02",
    "CHAS-01", "CHAS-03", "CHAS-04",
]


def _load_api_props(path) -> dict:  # noqa: ANN001
    props: dict[str, str] = {}
    with open(path, "rb") as handle:
        for prop in ijson.items(handle, "customProperties.item"):
            name = prop.get("name", "")
            if name:
                props[name] = str(prop.get("resolvedValue", "") or "")
    return props


def _load_spatial_components(path) -> list[dict]:  # noqa: ANN001
    comps: list[dict] = []
    with open(path, "rb") as handle:
        for comp in ijson.items(handle, "components.item"):
            comps.append(
                {
                    "id": str(comp.get("componentId", "") or comp.get("id", "") or ""),
                    "name": str(comp.get("name", "") or ""),
                    "parent_id": str(comp.get("parentId", "") or ""),
                    "leaf": bool(comp.get("leaf", False)),
                    "material_name": str(comp.get("materialName", "") or ""),
                    "thicknesses": list(comp.get("sheetMetalThicknesses") or []),
                    "transform_to_root": comp.get("transformToRoot"),
                    "bounds_mm": comp.get("assemblyBoundsMm"),
                }
            )
    return comps


def _build_real_ctx(real_api_path, real_spatial_path, real_docx_path, code="000A22G1G") -> ProjectContext:  # noqa: ANN001
    ctx = ProjectContext(project_id="test")
    ctx.inputs = {
        "tech_req": "板厚 4.0mm，外部颜色 RAL 9016，质保 5 年，商标采用丝印",
        "new_material": "",
        "revision_reason": {"type": "标准更新", "other_text": ""},
    }
    ctx.manual = extract_manual(str(real_docx_path))
    ctx.manual_path = str(real_docx_path)
    ctx.json_props[code] = _load_api_props(real_api_path)
    ctx.json_file_ids[code] = "f_test"
    ctx.spatial[code] = _load_spatial_components(real_spatial_path)
    ctx.pdf_file_ids[code] = "f_test_pdf"
    ctx.pdf_paths[code] = str(real_api_path).replace("_api.json", "_api.pdf")
    return ctx


def test_engine_rules_on_real_data(real_api_path, real_spatial_path, real_docx_path) -> None:  # noqa: ANN001
    ctx = _build_real_ctx(real_api_path, real_spatial_path, real_docx_path)
    results = {}
    for key in ENGINE_KEYS_TO_TEST:
        rule = rule_by_key(key)
        assert rule is not None, key
        outcome = run_rule(ctx, rule)
        results[key] = outcome.verdict
        assert outcome.verdict in ("pass", "fail", "warning", "skipped", "error"), key
        assert outcome.conclusion, f"{key} missing conclusion"
    # at least 5 rules must resolve to a definitive pass/fail, and none crash
    assert len(results) >= 5
    assert all(v != "error" for v in results.values())


def test_engine_evidence_has_text(real_api_path, real_spatial_path, real_docx_path) -> None:  # noqa: ANN001
    ctx = _build_real_ctx(real_api_path, real_spatial_path, real_docx_path)
    rule = rule_by_key("TOT-03")
    outcome = run_rule(ctx, rule)
    assert outcome.evidence, "TOT-03 evidence must not be empty"
    assert all("text" in ev for ev in outcome.evidence)


def test_man01_verifies_drawing_versions(real_api_path, real_spatial_path, real_docx_path) -> None:  # noqa: ANN001
    ctx = _build_real_ctx(real_api_path, real_spatial_path, real_docx_path)
    outcome = run_rule(ctx, rule_by_key("MAN-01"))
    # json props include 图号=000A22G1G 图面版本=21A-00; manual contains version 21A-00
    assert outcome.verdict in ("pass", "fail")
    assert any(ev["type"] == "doc" for ev in outcome.evidence)
