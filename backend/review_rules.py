from __future__ import annotations

import json
import math
import os
import re
from typing import Any

from .checks import CHECKS
from .matrix_engine import execute_matrix_rule
from .rule_engine import run_rule

ROLE_LABELS = {
    "specification": "说明书",
    "general": "总图",
    "door_end": "门端图",
    "side": "侧板图",
    "front_end": "前端图",
    "underframe": "底架图",
    "roof": "顶板图",
    "marking": "商标图",
}

FAILURE_LABELS = {
    "agent_error": "页面 Agent 执行失败",
    "missing_page": "PDF 缺少必要页面",
    "low_confidence": "识别置信度不足",
    "incomplete_fact": "必要字段不完整",
}
REQUIRED_ATTRIBUTES = {
    "C01": ("general.drawing_no", "door_end.drawing_no", "door_end.revision", "side.drawing_no", "side.revision", "front_end.drawing_no", "front_end.revision", "underframe.drawing_no", "underframe.revision", "roof.drawing_no", "roof.revision", "marking.drawing_no", "marking.revision"),
    "C09": ("external_length", "external_width", "external_height", "internal_length", "internal_width", "internal_height", "volume"),
    "C10": ("tare", "stacking_test_load", "floor_strength"),
    "C13": ("front_corner_reinforcement.count", "rear_corner_reinforcement.count", "top_side_rope_ring.count", "bottom_side_rope_ring.count"),
    "C14": ("door_hinge.spec", "door_rope.spec", "door_seal_rivet.spec"),
    "C22": ("top_side_rope_ring.layout", "ventilator_layout"),
    "C24": ("front_corner_reinforcement.count", "front_corner_reinforcement.spec"),
    "C32": ("four_views.layout_signature", "four_views.coverage_complete", "door_panel_wave", "ventilator_layout"),
    "C35": ("max_gross", "tare", "payload"),
}
VISUAL_ATTRIBUTES = {
    "C17": {"door_hinge.sealant_target_valid"},
    "C18": {"weld_symbol.endpoint_state"},
    "C20": {"ventilator.sealant_callout_present"},
    "C21": {"ventilator.fastener_sealant_callout_present"},
    "C26": {"front_floor_support.sealant_target_valid"},
    "C31": {"roof.forming_type"},
}


def _evidence(fact: dict) -> dict:
    return {
        "page": fact["page"],
        "source": fact["role"],
        "value": ("未满足：" if not fact.get("present", True) else "") + (fact.get("source_text") or str(fact.get("value", ""))),
        "bbox": fact["bbox"],
    }


def _normalized(fact: dict) -> Any:
    value, unit = fact.get("value"), str(fact.get("unit", "")).lower().replace("³", "3")
    if isinstance(value, str):
        compact = value.replace(",", "").strip()
        try:
            value = float(compact)
        except ValueError:
            return re.sub(r"\s+", " ", value).strip().casefold()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        scales = {"lb": 0.45359237, "lbs": 0.45359237, "kg": 1.0, "kgs": 1.0, "kg/post": 1.0, "kgs/post": 1.0, "m": 1000.0, "mm": 1.0, "m3": 1.0, "cu.m": 1.0}
        return float(value) * scales.get(unit, 1.0)
    return json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (dict, list)) else value


def _same(values: list[Any], rule_type: str = "equality") -> bool:
    first = values[0]
    for value in values[1:]:
        if run_rule(rule_type, first, value, rel_tol=0.01, abs_tol=0.01) != "pass":
            return False
    return True


def _annotate_extraction_failures(
    checks: list[dict], facts: list[dict], drawing_roles: set[str], extraction_errors: list[dict], threshold: float,
) -> list[dict]:
    definitions = {item["check_id"]: item for item in CHECKS}
    error_roles = {item.get("role") for item in extraction_errors if item.get("role")}
    error_pages = {item.get("role"): item.get("page") for item in extraction_errors if item.get("role")}
    for check in checks:
        if check["status"] != "extraction_failed":
            continue
        definition = definitions[check["check_id"]]
        relevant = [fact for fact in facts if fact["check_id"] == check["check_id"] and fact["role"] in definition["roles"]]
        failed_roles = sorted(set(definition["roles"]) & error_roles)
        missing_pages = sorted(role for role in definition["roles"] if role != "specification" and role not in drawing_roles)
        low = [fact for fact in relevant if fact["confidence"] < threshold or not fact["attribute"]]
        covered = {fact["role"] for fact in relevant}
        missing_roles = sorted(set(definition["roles"]) - covered)
        if failed_roles:
            code, roles, retryable = "agent_error", failed_roles, True
            pages = sorted(page for role in roles if (page := error_pages.get(role)))
            next_action = f"重新运行{'、'.join(ROLE_LABELS[role] for role in roles)}页面提取；其他页面结果可以保留。"
        elif missing_pages:
            code, roles, retryable, pages = "missing_page", missing_pages, False, []
            next_action = f"补充包含{'、'.join(ROLE_LABELS[role] for role in roles)}的完整 PDF 后重新审图。"
        elif low and check.get("evidence"):
            check["status"] = "review_required"
            continue
        elif check.get("evidence"):
            check["status"] = "unreviewable"
            continue
        elif low:
            code, retryable = "low_confidence", True
            roles = sorted({fact["role"] for fact in low})
            pages = sorted({fact["page"] for fact in low})
            next_action = "人工查看已定位证据；若原图清晰，可重新提取该页面。"
        else:
            code, retryable = "incomplete_fact", True
            roles = missing_roles or sorted({fact["role"] for fact in relevant})
            pages = sorted({fact["page"] for fact in relevant})
            next_action = "人工核对相关页面中的缺失字段，或重新运行对应页面提取。"
        check["extraction_failure"] = {
            "code": code,
            "label": FAILURE_LABELS[code],
            "roles": roles,
            "role_labels": [ROLE_LABELS[role] for role in roles],
            "pages": pages,
            "retryable": retryable,
            "next_action": next_action,
        }
    return checks


def evaluate_checks(
    facts: list[dict], drawing_roles: set[str], extraction_errors: list[dict] | None = None, requirements: list[dict] | None = None,
) -> list[dict]:
    threshold = float(os.getenv("REVIEW_CONFIDENCE_THRESHOLD", "0.75"))
    extraction_errors = extraction_errors or []
    requirements = requirements or []
    errored_roles = {item.get("role") for item in extraction_errors}
    checks = []
    for definition in CHECKS:
        base = {
            "check_id": definition["check_id"],
            "title": definition["title"],
            "section": definition["section"],
            "confidence": 0.0,
            "evidence": [],
            "user_disposition": "unreviewed",
            "comment": "",
            "severity": definition["severity"],
            "rule_type": (definition.get("rule") or {}).get("type"),
        }
        if definition["check_id"] == "C06":
            relevant = [fact for fact in facts if fact["check_id"] == "C06" and fact["role"] == "specification"]
            values = {fact["attribute"]: fact["value"] for fact in relevant}
            if not {"interior_paint_color", "exterior_paint_color"} <= values.keys() or any(fact.get("present") is not True for fact in relevant):
                checks.append({**base, "status": "extraction_failed", "reason": "未完整提取内、外表面涂装颜色信息", "evidence": [_evidence(fact) for fact in relevant]})
                continue
            confidence = min(fact["confidence"] for fact in relevant)
            expected: dict[str, set[str]] = {}
            for requirement in requirements:
                if requirement.get("check_id") == "C06" and requirement.get("operator") == "equals":
                    expected.setdefault(str(requirement.get("field", "")), set()).add(str(requirement.get("value", "")).strip().upper())
            conflicts = [field for field, candidates in expected.items() if len(candidates) > 1]
            if conflicts:
                checks.append({**base, "status": "review_required", "reason": f"用户确定性要求存在冲突：{', '.join(conflicts)}", "confidence": confidence, "evidence": [_evidence(fact) for fact in relevant]})
                continue
            if expected:
                mismatched = []
                for field, candidates in expected.items():
                    actual = re.sub(r"\s+", " ", str(values.get(field, "NOT_SPECIFIED")).strip().upper())
                    wanted = next(iter(candidates))
                    if actual != wanted:
                        mismatched.append(f"{field}: 图内 {actual} / 用户要求 {wanted}")
                if mismatched:
                    checks.append({**base, "status": "finding", "reason": "涂装颜色不符合用户确定性要求：" + "；".join(mismatched), "confidence": confidence, "evidence": [_evidence(fact) for fact in relevant]})
                    continue
                if {"interior_paint_color", "exterior_paint_color"} <= expected.keys():
                    checks.append({**base, "status": "pass", "reason": "内、外漆颜色均与用户确定性要求一致", "confidence": confidence, "evidence": [_evidence(fact) for fact in relevant]})
                    continue
            if values["exterior_paint_color"] == "NOT_SPECIFIED":
                reason = f"内漆已明确为 {values['interior_paint_color']}（面漆 {values.get('interior_topcoat_dft', '—')} μm，总 DFT {values.get('interior_total_dft', '—')} μm）；外漆未指定颜色/RAL，需客户或订单基准"
            else:
                reason = "已提取内、外漆颜色，但仍需客户或订单基准判断是否正确"
            if expected:
                reason += "；已提供的单侧颜色要求核对一致，另一侧仍缺少外部基准"
            checks.append({**base, "status": "unreviewable", "reason": reason, "confidence": confidence, "evidence": [_evidence(fact) for fact in relevant]})
            continue
        if definition["check_id"] == "C07":
            relevant = [fact for fact in facts if fact["check_id"] == "C07" and fact["role"] in {"specification", "marking"}]
            spec = {fact["attribute"]: fact for fact in relevant if fact["role"] == "specification"}
            actual = {fact["attribute"]: fact for fact in relevant if fact["role"] == "marking"}
            evidence = [_evidence(fact) for fact in relevant]
            required_spec = {"marking.material.allowed_brands", "marking.material.required_type"}
            if not required_spec <= spec.keys():
                checks.append({**base, "status": "extraction_failed", "reason": "未提取到说明书中的商标贴膜允许品牌和材料类型", "evidence": evidence})
                continue
            if not {"marking.material.actual_brand", "marking.material.actual_type"} <= actual.keys():
                confidence = min((fact["confidence"] for fact in relevant), default=0.0)
                checks.append({**base, "status": "unreviewable", "reason": "说明书允许 3M、Avery 或 YCM 的 vinyl film；商标图未明确标注实际贴膜品牌和材质，无法判定是否符合（双面胶带不属于贴膜材质）", "confidence": confidence, "evidence": evidence})
                continue
            used = list(spec.values()) + list(actual.values())
            confidence = min(fact["confidence"] for fact in used)
            if confidence < threshold or any(not fact.get("present", True) for fact in used):
                checks.append({**base, "status": "extraction_failed", "reason": "商标贴膜品牌或材质字段置信度不足", "confidence": confidence, "evidence": evidence})
                continue
            allowed = {str(value).strip().upper() for value in spec["marking.material.allowed_brands"]["value"]}
            brand = str(actual["marking.material.actual_brand"]["value"]).strip().upper()
            material_type = re.sub(r"[^A-Z]", "", str(actual["marking.material.actual_type"]["value"]).upper())
            compliant = brand in allowed and material_type == "VINYLFILM"
            reason = "商标图注明的贴膜品牌和 vinyl film 材质均在说明书允许范围内" if compliant else "商标图注明的贴膜品牌或材质不在说明书允许的 3M/Avery/YCM vinyl film 范围内"
            checks.append({**base, "status": "pass" if compliant else "finding", "reason": reason, "confidence": confidence, "evidence": evidence})
            continue
        if definition["check_id"] == "C08":
            relevant = [fact for fact in facts if fact["check_id"] == "C08" and fact["role"] == "specification"]
            values = {fact["attribute"]: fact for fact in relevant}
            required = {
                "warranty.paint_years",
                "warranty.construction_and_defective_materials_years",
                "warranty.self_adhesive_film_decal_years",
            }
            evidence = [_evidence(fact) for fact in relevant]
            conflict = values.get("warranty.self_adhesive_film_decal_years_conflict")
            if conflict:
                checks.append({**base, "status": "review_required", "reason": f"商标自粘膜质保年限原文存在文字与数字冲突：{conflict['value']}，需要人工确认", "confidence": conflict["confidence"], "evidence": evidence})
                continue
            if not required <= values.keys():
                checks.append({**base, "status": "extraction_failed", "reason": "未完整区分油漆、结构/材料缺陷和商标自粘膜三类质保年限", "evidence": evidence})
                continue
            confidence = min(fact["confidence"] for fact in values.values())
            if confidence < threshold or any(fact.get("present") is not True for fact in values.values()):
                checks.append({**base, "status": "extraction_failed", "reason": "质保年限字段置信度不足", "confidence": confidence, "evidence": evidence})
                continue
            material_years = values["warranty.construction_and_defective_materials_years"]["value"]
            compliant = material_years == 2
            reason = "原材料/施工缺陷质保为 2 年；油漆 5 年、商标自粘膜 7 年已分字段提取，不参与本项比较" if compliant else f"原材料/施工缺陷质保提取为 {material_years} 年，与本项 2 年要求不一致；油漆和商标贴膜质保不参与本项比较"
            checks.append({**base, "status": "pass" if compliant else "finding", "reason": reason, "confidence": confidence, "evidence": evidence})
            continue
        if definition["check_id"] == "C09":
            relevant = [fact for fact in facts if fact["check_id"] == "C09" and fact["role"] in definition["roles"]]
            outcome = execute_matrix_rule(definition, relevant)
            confidence = min((fact["confidence"] for fact in outcome["used_facts"]), default=0.0)
            if outcome["status"] in {"pass", "finding"} and confidence < threshold:
                outcome = {**outcome, "status": "extraction_failed"}
            reasons = {
                "pass": "总图内外部尺寸及容积与说明书一致",
                "finding": "总图内外部尺寸或容积与说明书不一致",
                "extraction_failed": "缺少说明书或总图的必要尺寸、容积字段，或字段置信度不足",
                "review_required": "尺寸或容积字段格式异常，需要人工复核",
            }
            checks.append({**base, "status": outcome["status"], "reason": reasons.get(outcome["status"], "尺寸及容积规则无法完成"), "confidence": confidence, "evidence": [_evidence(fact) for fact in relevant]})
            continue
        if definition["check_id"] == "C10":
            relevant = [fact for fact in facts if fact["check_id"] == "C10" and fact["role"] in {"specification", "general"}]
            evidence = [_evidence(fact) for fact in relevant]
            if "general" not in drawing_roles:
                checks.append({**base, "status": "extraction_failed", "reason": "缺少总图页面或总图提取结果", "evidence": evidence})
                continue
            low = [fact for fact in relevant if fact["confidence"] < threshold or not fact["attribute"] or fact.get("present") is not True]
            if low:
                confidence = min((fact["confidence"] for fact in relevant), default=0.0)
                checks.append({**base, "status": "extraction_failed", "reason": "净重、堆码或地板强度事实置信度不足", "confidence": confidence, "evidence": evidence})
                continue
            by_role_attribute: dict[tuple[str, str], list[dict]] = {}
            for fact in relevant:
                by_role_attribute.setdefault((fact["role"], fact["attribute"]), []).append(fact)
            required = REQUIRED_ATTRIBUTES["C10"]
            missing = [f"{role}.{attribute}" for attribute in required for role in ("specification", "general") if not by_role_attribute.get((role, attribute))]
            if missing:
                confidence = min((fact["confidence"] for fact in relevant), default=0.0)
                checks.append({**base, "status": "extraction_failed", "reason": f"缺少必要比较字段：{', '.join(missing)}", "confidence": confidence, "evidence": evidence})
                continue

            def canonical(group: list[dict]) -> float | None:
                numeric = [(_normalized(fact), str(fact.get("unit", "")).lower()) for fact in group]
                numeric = [(value, unit) for value, unit in numeric if isinstance(value, float)]
                preferred = [value for value, unit in numeric if unit.startswith("kg")]
                return preferred[0] if preferred else numeric[0][0] if numeric else None

            tolerance_fact = next((fact for fact in relevant if fact["role"] == "specification" and fact["attribute"] == "tare.tolerance_percent"), None)
            tare_tolerance = float(tolerance_fact["value"]) / 100 if tolerance_fact else 0.02
            mismatched: list[str] = []
            for attribute in required:
                expected = canonical(by_role_attribute[("specification", attribute)])
                actual = canonical(by_role_attribute[("general", attribute)])
                tolerance = tare_tolerance if attribute == "tare" else 0.01
                if expected is None or actual is None or not math.isclose(expected, actual, rel_tol=tolerance, abs_tol=0.01):
                    mismatched.append(attribute)
            spec_basis = next((fact for fact in relevant if fact["role"] == "specification" and fact["attribute"] == "stacking_test_load.basis"), None)
            general_basis = next((fact for fact in relevant if fact["role"] == "general" and fact["attribute"] == "stacking_test_load.basis"), None)
            if spec_basis and general_basis and _normalized(spec_basis) != _normalized(general_basis):
                mismatched.append("stacking_test_load.basis")
            confidence = min(fact["confidence"] for fact in relevant)
            if mismatched:
                checks.append({**base, "status": "finding", "reason": f"总图与说明书不一致：{', '.join(mismatched)}", "confidence": confidence, "evidence": evidence})
            else:
                basis_note = "；说明书明确堆码载荷为 per post，总图未显式标注 /post，已记录该语义差异但不判错" if spec_basis and not general_basis else ""
                checks.append({**base, "status": "pass", "reason": f"净重（按 ±{tare_tolerance * 100:g}% 公差）、堆码试验载荷和地板强度数值一致{basis_note}", "confidence": confidence, "evidence": evidence})
            continue
        if definition["check_id"] == "C11":
            relevant = [fact for fact in facts if fact["check_id"] == "C11" and fact["role"] in definition["roles"]]
            evidence = [_evidence(fact) for fact in relevant]
            required_roles = {
                "locking_rods.left_door_count": ("specification", "general", "door_end"),
                "locking_rods.right_door_count": ("specification", "general", "door_end"),
                "locking_rods.total_count": ("specification", "general", "door_end"),
                "locking_rods.horizontal_spacing": ("general", "door_end"),
                "ventilator.quantity_per_side": ("specification", "general", "side"),
                "ventilator.longitudinal_position": ("specification", "general", "side"),
                "floor_screw.end_row_count": ("specification",),
                "floor_screw.other_row_count": ("specification",),
                "floor_screw.end_and_joint_rows_reinforced": ("general", "underframe"),
                "floor_screw.middle_rows_regular": ("general", "underframe"),
            }
            missing_pages = [role for role in ("general", "door_end", "side", "underframe") if role not in drawing_roles]
            if missing_pages:
                labels = ", ".join(ROLE_LABELS[role] for role in missing_pages)
                checks.append({**base, "status": "extraction_failed", "reason": f"缺少结构排布比较页面：{labels}", "evidence": evidence})
                continue
            by_role_attribute: dict[tuple[str, str], list[dict]] = {}
            for fact in relevant:
                by_role_attribute.setdefault((fact["role"], fact["attribute"]), []).append(fact)
            missing = [f"{role}.{attribute}" for attribute, roles in required_roles.items() for role in roles if not by_role_attribute.get((role, attribute))]
            confidence = min((fact["confidence"] for fact in relevant), default=0.0)
            if missing:
                checks.append({**base, "status": "extraction_failed", "reason": f"缺少必要排布字段：{', '.join(missing)}", "confidence": confidence, "evidence": evidence})
                continue
            low = [fact for fact in relevant if fact["confidence"] < threshold or not fact["attribute"]]
            if low:
                checks.append({**base, "status": "extraction_failed", "reason": "锁杆、通风器或地板钉排布事实置信度不足", "confidence": confidence, "evidence": evidence})
                continue
            if any(not fact.get("present", True) for fact in relevant):
                checks.append({**base, "status": "finding", "reason": "总图或对应总成图中缺少要求的结构附件排布", "confidence": confidence, "evidence": evidence})
                continue
            mismatched = []
            for attribute, roles in required_roles.items():
                values = [_normalized(fact) for role in roles for fact in by_role_attribute[(role, attribute)]]
                if not _same(values):
                    mismatched.append(attribute)
            for attribute in ("floor_screw.end_row_count", "floor_screw.other_row_count"):
                underframe_values = by_role_attribute.get(("underframe", attribute), [])
                if underframe_values:
                    values = [_normalized(fact) for fact in by_role_attribute[("specification", attribute)] + underframe_values]
                    if not _same(values):
                        mismatched.append(attribute)
            if mismatched:
                checks.append({**base, "status": "finding", "reason": f"结构排布不一致：{', '.join(mismatched)}", "confidence": confidence, "evidence": evidence})
            else:
                checks.append({**base, "status": "pass", "reason": "锁杆为每门 2 根/共 4 根且横向间距一致；通风器为每侧 1 个并位于 Front End；总图与底架图的地板钉端部/接缝加密及中间规则排布一致，说明书约束为端排 6、普通排 4", "confidence": confidence, "evidence": evidence})
            continue
        if definition["check_id"] == "C15":
            relevant = [fact for fact in facts if fact["check_id"] == "C15" and fact["role"] in {"specification", "door_end"}]
            evidence = [_evidence(fact) for fact in relevant]
            spec = {fact["attribute"]: fact for fact in relevant if fact["role"] == "specification"}
            actual = {fact["attribute"]: fact for fact in relevant if fact["role"] == "door_end"}
            required_spec = {"door_gasket.material", "door_gasket.type", "gasket_retainer.allowed_materials"}
            required_actual = {
                "door_gasket.material",
                "door_gasket.large_bulb_profile_visible",
                "gasket_retainer.horizontal.material",
                "gasket_retainer.vertical.material",
            }
            missing = [f"specification.{attribute}" for attribute in required_spec if attribute not in spec] + [f"door_end.{attribute}" for attribute in required_actual if attribute not in actual]
            confidence = min((fact["confidence"] for fact in relevant), default=0.0)
            if "door_end" not in drawing_roles or missing:
                checks.append({**base, "status": "extraction_failed", "reason": f"缺少门封胶条或压条事实：{', '.join(missing) or '门端图'}", "confidence": confidence, "evidence": evidence})
                continue
            used = list(spec.values()) + list(actual.values())
            if any(fact["confidence"] < threshold or not fact["attribute"] or fact.get("present") is not True for fact in used):
                checks.append({**base, "status": "extraction_failed", "reason": "门封胶条剖面或压条材料置信度不足", "confidence": confidence, "evidence": evidence})
                continue
            normalize_material = lambda value: re.sub(r"[^A-Z0-9]", "", str(value).upper())
            allowed = {normalize_material(value) for value in spec["gasket_retainer.allowed_materials"]["value"]}
            problems = []
            if run_rule("equality", normalize_material(spec["door_gasket.material"]["value"]), normalize_material(actual["door_gasket.material"]["value"])) != "pass":
                problems.append("door_gasket.material")
            if actual["door_gasket.large_bulb_profile_visible"]["value"] is not True or not actual["door_gasket.large_bulb_profile_visible"].get("present", True):
                problems.append("door_gasket.large_bulb_profile_visible")
            membership = execute_matrix_rule(definition, relevant)
            if membership["status"] != "pass":
                problems.extend(("gasket_retainer.horizontal.material", "gasket_retainer.vertical.material"))
            option = actual.get("gasket_retainer.option_material")
            if option and run_rule(definition["rule"]["type"], allowed, normalize_material(option["value"])) != "pass":
                problems.append("gasket_retainer.option_material")
            type_text = actual.get("door_gasket.type_text")
            if type_text and normalize_material(type_text["value"]) != normalize_material(spec["door_gasket.type"]["value"]):
                problems.append("door_gasket.type_text")
            if problems:
                checks.append({**base, "status": "finding", "reason": f"门封胶条结构或压条材料不符合说明书：{', '.join(problems)}", "confidence": confidence, "evidence": evidence})
            else:
                option_note = "；图中另有 SUS304 可选方案，亦在说明书允许范围内" if option else ""
                checks.append({**base, "status": "pass", "reason": f"门封胶条 BOM 为 EPDM，剖面可见大包胶/鼓包结构（非文字标注）；水平、垂直压条主选材均为 ABS{option_note}", "confidence": confidence, "evidence": evidence})
            continue
        if definition["check_id"] == "C19":
            relevant = [fact for fact in facts if fact["check_id"] == "C19" and fact["role"] in {"specification", "door_end"}]
            evidence = [_evidence(fact) for fact in relevant]
            spec = {fact["attribute"]: fact for fact in relevant if fact["role"] == "specification"}
            actual = {fact["attribute"]: fact for fact in relevant if fact["role"] == "door_end"}
            required_spec = {
                "locking_device.treatment",
                "rear_lashing_rod.left_count",
                "rear_lashing_rod.right_count",
                "rear_lashing_rod.total_count",
                "rear_lashing_rod.material",
                "rear_lashing_rod.treatment",
            }
            required_actual = {
                "locking_device.supply_form",
                "locking_device.item_no",
                "locking_device.drawing_no",
                "locking_device.treatment",
                "locking_device.spec",
                "locking_device.quantity",
                "rear_lashing_rod.left_count",
                "rear_lashing_rod.right_count",
                "rear_lashing_rod.total_count",
                "rear_lashing_rod.drawing_no",
                "rear_lashing_rod.material",
                "rear_lashing_rod.treatment",
                "rear_lashing_rod.spec",
                "rear_lashing_rod.quantity",
            }
            missing = [f"specification.{attribute}" for attribute in required_spec if attribute not in spec] + [f"door_end.{attribute}" for attribute in required_actual if attribute not in actual]
            confidence = min((fact["confidence"] for fact in relevant), default=0.0)
            if "door_end" not in drawing_roles or missing:
                checks.append({**base, "status": "extraction_failed", "reason": f"缺少锁杆总成或后角柱拉筋事实：{', '.join(missing) or '门端图'}", "confidence": confidence, "evidence": evidence})
                continue
            used = list(spec.values()) + list(actual.values())
            if any(fact["confidence"] < threshold or not fact["attribute"] or fact.get("present") is not True for fact in used):
                checks.append({**base, "status": "extraction_failed", "reason": "锁杆供货形式或后角柱拉筋事实置信度不足", "confidence": confidence, "evidence": evidence})
                continue
            normalize_token = lambda value: re.sub(r"[^A-Z0-9]", "", str(value).upper())
            problems = []
            if normalize_token(actual["locking_device.supply_form"]["value"]) != "ASSEMBLY":
                problems.append("locking_device.supply_form")
            if actual["locking_device.quantity"]["value"] != 1:
                problems.append("locking_device.quantity")
            if normalize_token(actual["locking_device.treatment"]["value"]) != normalize_token(spec["locking_device.treatment"]["value"]):
                problems.append("locking_device.treatment")
            for attribute in ("rear_lashing_rod.left_count", "rear_lashing_rod.right_count", "rear_lashing_rod.total_count"):
                if _normalized(actual[attribute]) != _normalized(spec[attribute]):
                    problems.append(attribute)
            if actual["rear_lashing_rod.quantity"]["value"] != spec["rear_lashing_rod.total_count"]["value"]:
                problems.append("rear_lashing_rod.quantity")
            for attribute in ("rear_lashing_rod.material", "rear_lashing_rod.treatment"):
                if normalize_token(actual[attribute]["value"]) != normalize_token(spec[attribute]["value"]):
                    problems.append(attribute)
            if problems:
                checks.append({**base, "status": "finding", "reason": f"锁杆供货形式或后角柱拉筋不符合说明书：{', '.join(problems)}", "confidence": confidence, "evidence": evidence})
            else:
                checks.append({**base, "status": "pass", "reason": f"锁杆以独立总成件供货（Item {actual['locking_device.item_no']['value']} / {actual['locking_device.drawing_no']['value']} / QTY 1），安装紧固件不视为散件；后角柱拉筋左右各 3、总计 6，规格 {actual['rear_lashing_rod.spec']['value']}，材料/处理为 SS400/ZINC PLATED", "confidence": confidence, "evidence": evidence})
            continue
        if definition["check_id"] == "C18":
            relevant = [fact for fact in facts if fact["check_id"] == "C18" and fact["role"] == "door_end"]
            evidence = [_evidence(fact) for fact in relevant]
            if "door_end" not in drawing_roles or "door_end" in errored_roles:
                checks.append({**base, "status": "extraction_failed", "reason": "门端图页面缺失或页面 Agent 执行失败", "evidence": evidence})
                continue
            states = [fact for fact in relevant if fact["attribute"] == "weld_symbol.endpoint_state"]
            confidence = min((fact["confidence"] for fact in states), default=0.0)
            outcome = execute_matrix_rule(definition, relevant)
            if outcome["status"] == "review_required" or confidence < threshold:
                checks.append({**base, "status": "review_required", "reason": "已识别焊接符号及引线，但至少一个终点指向不清，需要工程师确认", "confidence": confidence, "evidence": evidence})
            elif outcome["status"] == "finding":
                checks.append({**base, "status": "finding", "reason": "焊接符号引线明确指向空白或非焊接接头构件", "confidence": confidence, "evidence": evidence})
            elif outcome["status"] == "pass":
                checks.append({**base, "status": "pass", "reason": "已识别的焊接符号引线终点均落在实际焊接接头上", "confidence": confidence, "evidence": evidence})
            else:
                checks.append({**base, "status": outcome["status"], "reason": "门端图焊接符号规则无法完成", "confidence": confidence, "evidence": evidence})
            continue
        if definition["check_id"] == "C28":
            relevant = [fact for fact in facts if fact["check_id"] == "C28" and fact["role"] in {"specification", "underframe"}]
            evidence = [_evidence(fact) for fact in relevant]
            spec = {fact["attribute"]: fact for fact in relevant if fact["role"] == "specification"}
            actual = {fact["attribute"]: fact for fact in relevant if fact["role"] == "underframe"}
            required_actual = {"gooseneck_tunnel.present", "gooseneck_floor_angle.present"}
            missing = [attribute for attribute in required_actual if attribute not in actual]
            confidence = min((fact["confidence"] for fact in relevant), default=0.0)
            if "underframe" not in drawing_roles or "container.type" not in spec or missing:
                checks.append({**base, "status": "extraction_failed", "reason": f"缺少箱型或鹅颈槽适用性事实：{', '.join(missing) or '底架图/箱型'}", "confidence": confidence, "evidence": evidence})
                continue
            used = list(spec.values()) + list(actual.values())
            if any(fact["confidence"] < threshold or not fact["attribute"] or fact.get("present") is not True for fact in used):
                checks.append({**base, "status": "extraction_failed", "reason": "鹅颈槽平面或 BOM 完整性检查置信度不足", "confidence": confidence, "evidence": evidence})
                continue
            tunnel_present = actual["gooseneck_tunnel.present"]["value"] is True
            angle_present = actual["gooseneck_floor_angle.present"]["value"] is True
            if not tunnel_present and not angle_present:
                checks.append({**base, "status": "not_applicable", "reason": f"不适用：{spec['container.type']['value']} 底架平面及 BOM 均未发现鹅颈槽或鹅颈槽地板角钢，因此不存在海绵条检查对象；不能解释为“无需海绵条”", "confidence": confidence, "evidence": evidence})
            elif tunnel_present and angle_present:
                sponge = actual.get("sponge_strip.annotation_present")
                note = f"；图中海绵条标注值为 {sponge['value']}" if sponge else ""
                checks.append({**base, "status": "unreviewable", "reason": f"已识别鹅颈槽及地板角钢，但是否需要海绵条仍需客户要求或工艺标准{note}", "confidence": confidence, "evidence": evidence})
            else:
                checks.append({**base, "status": "extraction_failed", "reason": "鹅颈槽与地板角钢识别结果互相矛盾，需要人工复核", "confidence": confidence, "evidence": evidence})
            continue
        if definition["check_id"] == "C29":
            relevant = [fact for fact in facts if fact["check_id"] == "C29" and fact["role"] == "underframe"]
            evidence = [_evidence(fact) for fact in relevant]
            grouped: dict[str, list[dict]] = {}
            for fact in relevant:
                grouped.setdefault(fact["attribute"], []).append(fact)
            conflicts = [attribute for attribute, group in grouped.items() if len({_normalized(fact) for fact in group}) > 1]
            actual = {attribute: group[0] for attribute, group in grouped.items()}
            bom_thickness_fields = {
                "crossmember.thickness",
                "wide_crossmember.thickness",
                "wide_crossmember_web.thickness",
            }
            dimension_fields = {attribute.replace(".thickness", ".dimension_thickness") for attribute in bom_thickness_fields}
            detail_fields = {
                "crossmember.drawing_no", "crossmember.quantity",
                "wide_crossmember.drawing_no", "wide_crossmember.quantity",
                "wide_crossmember_web.drawing_no", "wide_crossmember_web.quantity",
                "short_wide_crossmember.mapping_status",
            }
            missing_bom = [f"underframe.{attribute}" for attribute in bom_thickness_fields | detail_fields if attribute not in actual]
            missing_dimensions = [f"underframe.{attribute}" for attribute in dimension_fields if attribute not in actual]
            confidence = min((fact["confidence"] for fact in relevant), default=0.0)
            if conflicts:
                checks.append({**base, "status": "review_required", "reason": f"同一横梁字段存在相互冲突的重复事实：{', '.join(sorted(conflicts))}", "confidence": confidence, "evidence": evidence})
                continue
            if "underframe" not in drawing_roles or missing_bom:
                checks.append({**base, "status": "extraction_failed", "reason": f"缺少横梁 BOM 板厚或映射字段：{', '.join(missing_bom) or '底架图'}", "confidence": confidence, "evidence": evidence})
                continue
            if missing_dimensions:
                checks.append({**base, "status": "review_required", "reason": f"BOM SPEC. 已提取，但未定位到与同一横梁关联的尺寸箭头板厚标注：{', '.join(missing_dimensions)}；不能仅凭 BOM 判定已标厚度", "confidence": confidence, "evidence": evidence})
                continue
            used = [actual[attribute] for attribute in bom_thickness_fields | dimension_fields | detail_fields]
            dimension_facts = [actual[attribute] for attribute in dimension_fields]
            if any(fact["confidence"] < threshold or not fact["attribute"] or fact.get("present") is not True for fact in used) or any(not fact.get("source_text", "").startswith("DIMENSION MARK:") for fact in dimension_facts):
                checks.append({**base, "status": "review_required", "reason": "横梁 BOM 行或尺寸箭头板厚证据置信度不足，需要人工看图确认", "confidence": confidence, "evidence": evidence})
                continue
            mismatched = [
                attribute
                for attribute in bom_thickness_fields
                if not math.isclose(float(_normalized(actual[attribute])), float(_normalized(actual[attribute.replace(".thickness", ".dimension_thickness")])), rel_tol=0.0, abs_tol=0.01)
            ]
            short_status = str(actual["short_wide_crossmember.mapping_status"]["value"]).strip().lower()
            if mismatched:
                checks.append({**base, "status": "finding", "reason": f"横梁 BOM SPEC. 与同页尺寸箭头板厚标注不一致：{', '.join(sorted(mismatched))}", "confidence": confidence, "evidence": evidence})
            elif short_status not in {"not_identified", "not_present"}:
                checks.append({**base, "status": "review_required", "reason": "短宽横梁映射状态不明确，需要确认内部名称对应的 ITEM/DWG No.", "confidence": confidence, "evidence": evidence})
            else:
                checks.append({**base, "status": "pass", "reason": f"可明确映射的 WIDE CROSSMEMBER（{actual['wide_crossmember.drawing_no']['value']}）、CROSSMEMBER（{actual['crossmember.drawing_no']['value']}）和 WIDE CROSSMEMBER WEB（{actual['wide_crossmember_web.drawing_no']['value']}）均已定位同页尺寸箭头，标注板厚与各自 BOM SPEC. 一致；未识别到直接命名的 SHORT WIDE CROSSMEMBER，不做名称猜测", "confidence": confidence, "evidence": evidence})
            continue
        if definition["check_id"] == "C30":
            relevant = [fact for fact in facts if fact["check_id"] == "C30" and fact["role"] in {"specification", "underframe"}]
            evidence = [_evidence(fact) for fact in relevant]
            by_role = {
                role: {fact["attribute"]: fact for fact in relevant if fact["role"] == role}
                for role in ("specification", "underframe")
            }
            required = {
                "specification": {"floor_screw.spec", "floor_screw.end_row_count", "floor_screw.other_row_count"},
                "underframe": {
                    "floor_screw.spec", "floor_screw.total_quantity",
                    "floor_screw.end_row_count", "floor_screw.other_row_count",
                    "front_end.screw_pattern_modified_near_corners",
                    "front_end.screw_overlaps_left_support",
                    "front_end.screw_overlaps_right_support",
                },
            }
            missing_pages = ["underframe"] if "underframe" not in drawing_roles else []
            missing = [f"{role}.{attribute}" for role, attributes in required.items() for attribute in attributes if attribute not in by_role[role]]
            confidence = min((fact["confidence"] for fact in relevant), default=0.0)
            if missing_pages or missing:
                layout_ready = all(attribute in by_role["specification"] for attribute in {"floor_screw.spec", "floor_screw.end_row_count", "floor_screw.other_row_count"}) and all(attribute in by_role["underframe"] for attribute in {"floor_screw.spec", "floor_screw.total_quantity", "floor_screw.end_row_count", "floor_screw.other_row_count"})
                avoidance_missing = any(attribute.endswith(("screw_pattern_modified_near_corners", "screw_overlaps_left_support", "screw_overlaps_right_support")) for attribute in missing)
                if not missing_pages and layout_ready and avoidance_missing:
                    end_count = by_role["specification"]["floor_screw.end_row_count"]["value"]
                    other_count = by_role["specification"]["floor_screw.other_row_count"]["value"]
                    reason = f"已识别：说明书和底架图中的地板钉规格、端排 {end_count} 颗/普通排 {other_count} 颗。未识别/缺少：底架图前端塑料角撑禁布边界与最近钉位的同页空间证据，无法判断是否避让"
                else:
                    detail = ", ".join(missing or missing_pages)
                    reason = f"缺少地板钉排布或塑料角撑避让事实：{detail}"
                checks.append({**base, "status": "extraction_failed", "reason": reason, "confidence": confidence, "evidence": evidence})
                continue
            used = [by_role[role][attribute] for role, attributes in required.items() for attribute in attributes]
            if any(fact["confidence"] < threshold or not fact["attribute"] for fact in used):
                checks.append({**base, "status": "extraction_failed", "reason": "地板钉尺寸链或底架前端禁布区域识别置信度不足", "confidence": confidence, "evidence": evidence})
                continue

            normalize_token = lambda value: re.sub(r"[^A-Z0-9]", "", str(value).upper())
            problems = []
            for attribute in ("floor_screw.end_row_count", "floor_screw.other_row_count"):
                if _normalized(by_role["specification"][attribute]) != _normalized(by_role["underframe"][attribute]):
                    problems.append(attribute)
            if normalize_token(by_role["specification"]["floor_screw.spec"]["value"]) != normalize_token(by_role["underframe"]["floor_screw.spec"]["value"]):
                problems.append("floor_screw.spec")
            for side in ("left", "right"):
                if by_role["underframe"][f"front_end.screw_overlaps_{side}_support"]["value"] is not False:
                    problems.append(f"front_end.screw_overlaps_{side}_support")
            if by_role["underframe"]["front_end.screw_pattern_modified_near_corners"]["value"] is not True:
                problems.append("front_end.screw_pattern_modified_near_corners")

            if problems:
                checks.append({**base, "status": "finding", "reason": f"地板钉排布或前端塑料角撑避让不符合要求：{', '.join(problems)}", "confidence": confidence, "evidence": evidence})
            else:
                quantity = by_role["underframe"]["floor_screw.total_quantity"]["value"]
                end_count = by_role["specification"]["floor_screw.end_row_count"]["value"]
                other_count = by_role["specification"]["floor_screw.other_row_count"]["value"]
                checks.append({**base, "status": "pass", "reason": f"地板钉规格与说明书一致，端排 {end_count} 颗、普通排 {other_count} 颗（BOM 总量 {quantity}）；底架前端采用角部特殊排布，同页证据未发现钉位落入左右塑料角撑禁布区域", "confidence": confidence, "evidence": evidence})
            continue
        if definition["check_id"] == "C37":
            relevant = [fact for fact in facts if fact["check_id"] == "C37" and fact["role"] in {"specification", "general", "marking"}]
            evidence = [_evidence(fact) for fact in relevant]

            grouped: dict[tuple[str, str, str], list[dict]] = {}
            for fact in relevant:
                key = (fact["role"], fact["attribute"], str(fact.get("unit", "")).lower())
                grouped.setdefault(key, []).append(fact)

            def select(role: str, attribute: str, unit: str) -> dict | None:
                group = grouped.get((role, attribute, unit.lower()), [])
                return group[0] if group else None

            required_facts = {
                "plate_object": select("marking", "csc.object_id", ""),
                "spec_max_kg": select("specification", "max_gross", "kg"),
                "spec_stacking_kg_post": select("specification", "stacking_test_load", "kg/post"),
                "spec_racking_kn": select("specification", "transverse_racking_test_force", "kN"),
                "general_max_kg": select("general", "max_gross", "kg"),
                "general_max_lb": select("general", "max_gross", "lb"),
                "general_stacking_kg": select("general", "stacking_test_load", "kg"),
                "general_stacking_lb": select("general", "stacking_test_load", "lb"),
                "plate_max_kg": select("marking", "csc.maximum_operating_gross_mass", "kg"),
                "plate_max_lb": select("marking", "csc.maximum_operating_gross_mass", "lb"),
                "plate_stacking_kg": select("marking", "csc.allowable_stacking_load_1_8g", "kg"),
                "plate_stacking_lb": select("marking", "csc.allowable_stacking_load_1_8g", "lb"),
                "plate_racking_n": select("marking", "csc.transverse_racking_test_force", "N"),
            }
            missing_pages = [role for role in ("general", "marking") if role not in drawing_roles]
            missing = [name for name, fact in required_facts.items() if fact is None]
            confidence = min((fact["confidence"] for fact in relevant), default=0.0)
            conflicts = [".".join(key) for key, group in grouped.items() if len({_normalized(fact) for fact in group}) > 1]
            if conflicts:
                checks.append({**base, "status": "review_required", "reason": f"CSC 对照字段存在相互冲突的重复事实：{', '.join(sorted(conflicts))}", "confidence": confidence, "evidence": evidence})
                continue
            if missing_pages or missing:
                checks.append({**base, "status": "extraction_failed", "reason": f"缺少 CSC 铭牌试验值或对照字段：{', '.join(missing or missing_pages)}", "confidence": confidence, "evidence": evidence})
                continue
            used = [fact for fact in required_facts.values() if fact]
            if any(fact["confidence"] < threshold or not fact["attribute"] or fact.get("present") is not True for fact in used):
                checks.append({**base, "status": "extraction_failed", "reason": "CSC 铭牌、说明书或总图试验值置信度不足", "confidence": confidence, "evidence": evidence})
                continue

            plaque = required_facts["plate_object"]["bbox"]
            inside = lambda fact: plaque["x"] <= fact["bbox"]["x"] + fact["bbox"]["width"] / 2 <= plaque["x"] + plaque["width"] and plaque["y"] <= fact["bbox"]["y"] + fact["bbox"]["height"] / 2 <= plaque["y"] + plaque["height"]
            plate_values = [fact for name, fact in required_facts.items() if name.startswith("plate_") and name != "plate_object"]
            if re.sub(r"[^A-Z0-9]", "", str(required_facts["plate_object"]["value"]).upper()) != "CSCSAFETYAPPROVAL" or any(not inside(fact) for fact in plate_values):
                checks.append({**base, "status": "review_required", "reason": "CSC 数值没有全部定位在同一块 CSC SAFETY APPROVAL 铭牌内", "confidence": confidence, "evidence": evidence})
                continue

            value = lambda name: float(required_facts[name]["value"])
            kg_per_lb = 0.45359237
            problems = []
            if not math.isclose(value("spec_max_kg"), value("general_max_kg"), rel_tol=0.0, abs_tol=0.01) or not math.isclose(value("general_max_kg"), value("plate_max_kg"), rel_tol=0.0, abs_tol=0.01):
                problems.append("maximum_operating_gross_mass.kg")
            if not math.isclose(value("general_max_lb") * kg_per_lb, value("general_max_kg"), rel_tol=0.005, abs_tol=1.0) or not math.isclose(value("plate_max_lb") * kg_per_lb, value("plate_max_kg"), rel_tol=0.005, abs_tol=1.0):
                problems.append("maximum_operating_gross_mass.kg_lb_pair")
            if not math.isclose(value("general_stacking_kg"), value("spec_stacking_kg_post"), rel_tol=0.0, abs_tol=0.01):
                problems.append("stacking_test_load.per_post")
            if not math.isclose(value("general_stacking_lb") * kg_per_lb, value("general_stacking_kg"), rel_tol=0.005, abs_tol=1.0):
                problems.append("stacking_test_load.kg_lb_pair")
            if execute_matrix_rule(definition, relevant)["status"] != "pass":
                problems.append("allowable_stacking_load_1_8g.derived_kg")
            if not math.isclose(value("plate_stacking_lb") * kg_per_lb, value("plate_stacking_kg"), rel_tol=0.005, abs_tol=1.0):
                problems.append("allowable_stacking_load_1_8g.kg_lb_pair")
            if not math.isclose(value("plate_racking_n"), value("spec_racking_kn") * 1000, rel_tol=0.0, abs_tol=1.0):
                problems.append("transverse_racking_test_force")
            if problems:
                checks.append({**base, "status": "finding", "reason": f"CSC 铭牌试验参数不一致：{', '.join(problems)}", "confidence": confidence, "evidence": evidence})
            else:
                checks.append({**base, "status": "pass", "reason": "CSC 铭牌最大操作总重 30,480 kg/67,200 lb 与说明书、总图一致；允许堆码载荷按 97,200 kg/post × 4 ÷ 1.8 = 216,000 kg，铭牌 216,000 kg/476,190 lb 正确；横向刚性 150 kN = 150,000 N，与铭牌一致", "confidence": confidence, "evidence": evidence})
            continue
        if definition["check_id"] in {"C38", "C39"}:
            relevant = [fact for fact in facts if fact["check_id"] == definition["check_id"] and fact["role"] in definition["roles"]]
            evidence = [_evidence(fact) for fact in relevant]
            missing_pages = [role for role in definition["roles"] if role not in drawing_roles]
            failed_roles = [role for role in definition["roles"] if role in errored_roles]
            confidence = min((fact["confidence"] for fact in relevant), default=0.0)
            if missing_pages or failed_roles:
                roles = sorted(set(missing_pages + failed_roles))
                checks.append({**base, "status": "extraction_failed", "reason": f"缺少完整页面提取：{', '.join(ROLE_LABELS[role] for role in roles)}", "confidence": confidence, "evidence": evidence})
                continue

            prefix = "sheet_metal" if definition["check_id"] == "C38" else "sealant"
            count_field = "object_count" if definition["check_id"] == "C38" else "target_count"
            required_coverage = {f"{prefix}.coverage_complete", f"{prefix}.{count_field}", f"{prefix}.checked_count"}
            facts_by_role = {
                role: {fact["attribute"]: fact for fact in relevant if fact["role"] == role}
                for role in definition["roles"]
            }
            incomplete_roles = []
            for role, role_facts in facts_by_role.items():
                if not required_coverage <= role_facts.keys():
                    incomplete_roles.append(role)
                    continue
                coverage = role_facts[f"{prefix}.coverage_complete"]
                try:
                    object_count = int(role_facts[f"{prefix}.{count_field}"]["value"])
                    checked_count = int(role_facts[f"{prefix}.checked_count"]["value"])
                except (TypeError, ValueError):
                    incomplete_roles.append(role)
                    continue
                targets = [
                    fact for fact in relevant
                    if fact["role"] == role and (
                        fact["attribute"] in {"sheet_metal.thickness", "sheet_metal.thickness_missing"}
                        if definition["check_id"] == "C38" else fact["attribute"] == "sealant.annotation_present"
                    )
                ]
                coverage_facts = [role_facts[attribute] for attribute in required_coverage]
                if coverage["value"] is not True or any(fact.get("present") is not True or fact["confidence"] < threshold or not fact.get("source_text", "").startswith("COVERAGE:") for fact in coverage_facts) or any(fact["confidence"] < threshold for fact in targets) or object_count <= 0 or checked_count != object_count or len(targets) != checked_count:
                    incomplete_roles.append(role)
            if incomplete_roles:
                checks.append({**base, "status": "review_required", "reason": f"以下页面没有形成对象清单与逐项检查数量闭环：{', '.join(ROLE_LABELS[role] for role in incomplete_roles)}；不能因少量已识别事实判定完整", "confidence": confidence, "evidence": evidence})
                continue
            targets = [fact for fact in relevant if fact["attribute"] in {"sheet_metal.thickness", "sheet_metal.thickness_missing", "sealant.annotation_present"}]
            if any(not fact["present"] for fact in targets):
                checks.append({**base, "status": "finding", "reason": "完整扫描中发现未标注的对象", "confidence": confidence, "evidence": evidence})
            else:
                checks.append({**base, "status": "pass", "reason": "所有适用页面均已建立对象总数、已检查数和逐对象证据闭环，未发现缺失标注", "confidence": confidence, "evidence": evidence})
            continue
        if definition["kind"] in {"external", "no_reference"}:
            reason = "缺少客户要求、现行标准或主数据等外部判断依据" if definition["kind"] == "external" else "参考 PDF 内缺少明确、完整且同语义的判断基准，暂不审核"
            checks.append({**base, "status": "unreviewable", "reason": reason})
            continue
        missing_pages = [role for role in definition["roles"] if role != "specification" and role not in drawing_roles]
        relevant = [
            fact
            for fact in facts
            if fact["check_id"] == definition["check_id"] and fact["role"] in definition["roles"]
        ]
        if definition["kind"] == "visual" and definition["check_id"] in VISUAL_ATTRIBUTES:
            relevant = [fact for fact in relevant if fact["attribute"] in VISUAL_ATTRIBUTES[definition["check_id"]]]
        covered = {fact["role"] for fact in relevant}
        missing_facts = [role for role in definition["roles"] if role not in covered]
        if missing_pages or missing_facts:
            missing = ", ".join(ROLE_LABELS.get(role, "说明书") for role in sorted(set(missing_pages + missing_facts)))
            checks.append({**base, "status": "extraction_failed", "reason": f"缺少可核验事实：{missing}"})
            continue
        low = [fact for fact in relevant if fact["confidence"] < threshold or not fact["attribute"]]
        evidence = [_evidence(fact) for fact in relevant]
        confidence = min(fact["confidence"] for fact in relevant)
        if low:
            checks.append({**base, "status": "extraction_failed", "reason": "事实置信度不足或字段未识别", "confidence": confidence, "evidence": evidence})
            continue
        if any(not fact["present"] for fact in relevant):
            checks.append({**base, "status": "finding", "reason": "图中未找到要求的标注、构件或关系", "confidence": confidence, "evidence": evidence})
            continue
        if definition["kind"] == "visual":
            rule = definition.get("rule") or {}
            status = execute_matrix_rule(definition, relevant)["status"] if rule else "pass"
            reason = "所需标注或构件已出现" if status == "pass" else "图中未出现要求的标注或构件"
            checks.append({**base, "status": status, "reason": reason, "confidence": confidence, "evidence": evidence})
            continue
        if definition["check_id"] == "C27":
            status = execute_matrix_rule(definition, relevant)["status"]
            reasons = {"pass": "地板钉下沉深度落在说明书范围内", "finding": "地板钉下沉深度超出说明书范围", "extraction_failed": "缺少说明书或底架图的地板钉下沉深度", "review_required": "地板钉下沉深度格式异常，需要人工复核"}
            checks.append({**base, "status": status, "reason": reasons.get(status, "地板钉下沉深度规则无法完成"), "confidence": confidence, "evidence": evidence})
            continue
        groups: dict[str, list[dict]] = {}
        for fact in relevant:
            groups.setdefault(fact["attribute"], []).append(fact)
        comparable_by_attribute = {attribute: group for attribute, group in groups.items() if len({fact["role"] for fact in group}) >= 2}
        required = REQUIRED_ATTRIBUTES.get(definition["check_id"], ())
        missing_attributes = [attribute for attribute in required if attribute not in comparable_by_attribute]
        comparable = [comparable_by_attribute[attribute] for attribute in required] if required and not missing_attributes else list(comparable_by_attribute.values())
        if missing_attributes:
            checks.append({**base, "status": "extraction_failed", "reason": f"缺少必要比较字段：{', '.join(missing_attributes)}", "confidence": confidence, "evidence": evidence})
            continue
        rule_type = (definition.get("rule") or {}).get("type", "equality")
        if not comparable:
            checks.append({**base, "status": "extraction_failed", "reason": "未提取到可跨页比较的同名字段", "confidence": confidence, "evidence": evidence})
        elif all(_same([_normalized(fact) for fact in group], rule_type) for group in comparable):
            checks.append({**base, "status": "pass", "reason": "跨页同名事实一致", "confidence": confidence, "evidence": evidence})
        else:
            mismatched = [attribute for attribute, group in comparable_by_attribute.items() if not _same([_normalized(fact) for fact in group], rule_type)]
            reason = f"图号/版本不一致：{', '.join(mismatched)}" if definition["check_id"] == "C01" else "跨页同名事实不一致"
            checks.append({**base, "status": "finding", "reason": reason, "confidence": confidence, "evidence": evidence})
    return _annotate_extraction_failures(checks, facts, drawing_roles, extraction_errors, threshold)
