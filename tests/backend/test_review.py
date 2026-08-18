from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pymupdf as fitz

from backend.review import ReviewPipeline, _extract_page, evaluate_checks, extract_specification_facts, parse_user_requirements, summarize_checks, validate_pdf


ROLES = ["general", "door_end", "side", "front_end", "underframe", "roof", "marking"]
TITLES = ["GENERAL ARRANGEMENT", "REAR END ASSEMBLY", "SIDE WALL ASSEMBLY", "FRONT END ASSEMBLY", "BASE ASSEMBLY", "ROOF ASSEMBLY", "MARKING ARRANGEMENT"]


class FakeCodex:
    def __init__(self) -> None:
        self.calls = 0
        self.summary_calls = 0
        self.prompts: list[str] = []

    def complete_json(self, prompt: str, jpeg: bytes, label: str) -> dict:
        page = int(label.split("-")[1])
        role = ROLES[page - 2]
        self.calls += 1
        self.prompts.append(prompt)
        observations = [{
            "check_id": "C40",
            "attribute": "C40.complete",
            "value": True,
            "unit": "",
            "present": True,
            "confidence": 0.95,
            "source_text": "C40",
            "bbox": {"x": -1, "y": 0.2, "width": 2, "height": 0.2},
        }]
        for check_id, prefix in (("C38", "sheet_metal"), ("C39", "sealant")):
            if check_id == "C39" and role == "roof":
                continue
            count_name = "object_count" if check_id == "C38" else "target_count"
            observations.extend([
                {"check_id": check_id, "attribute": "sheet_metal.thickness" if check_id == "C38" else "sealant.annotation_present", "value": f"{role}_object", "unit": "", "present": True, "confidence": 0.95, "source_text": f"{role} checked object", "bbox": {"x": 0.1, "y": 0.1, "width": 0.1, "height": 0.1}},
                {"check_id": check_id, "attribute": f"{prefix}.coverage_complete", "value": True, "unit": "", "present": True, "confidence": 0.95, "source_text": f"COVERAGE: {role} full scan", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}},
                {"check_id": check_id, "attribute": f"{prefix}.{count_name}", "value": 1, "unit": "pcs", "present": True, "confidence": 0.95, "source_text": f"COVERAGE: {role} eligible=1", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}},
                {"check_id": check_id, "attribute": f"{prefix}.checked_count", "value": 1, "unit": "pcs", "present": True, "confidence": 0.95, "source_text": f"COVERAGE: {role} checked=1", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}},
            ])
        if role == "general":
            observations.append({"check_id": "C09", "attribute": "external_length", "value": 6058, "unit": "mm", "present": True, "confidence": 0.95, "source_text": "6058 mm", "bbox": {"x": 0.1, "y": 0.1, "width": 0.1, "height": 0.1}})
        return {"role": role, "title": TITLES[page - 2], "observations": observations}

    def complete_text_json(self, prompt: str) -> dict:
        self.summary_calls += 1
        return {"headline": "无已确认问题，未完成项需人工复核", "issues": [], "blocked": [], "caveats": ["汇总不改变单项状态"]}


def make_pdf(path: Path) -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Technical Specification Drawing No. : GA-001 " + "A" * 50)
    page.insert_text((72, 100), "External Dimensions Length 6058 (0, -6) mm")
    for title in TITLES[:-1]:
        page = document.new_page(width=1200, height=800)
        page.insert_text((72, 72), f"TITLE: {title}")
    page = document.new_page(width=1200, height=800)
    page.insert_text((72, 72), "WEIGHT MARKS AND COMPANY LOGO")
    document.save(path)
    document.close()


class ReviewTests(unittest.TestCase):
    def test_pipeline_calls_one_vlm_per_drawing_and_returns_40_checks(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.pdf"
            make_pdf(path)
            fake = FakeCodex()
            result = ReviewPipeline(fake).run(path, "sample.pdf", "外漆颜色为 RAL 5010")
        self.assertEqual(fake.calls, 7)
        self.assertEqual(fake.summary_calls, 1)
        self.assertEqual(len(set(fake.prompts)), 7)
        all_prompts = "\n".join(fake.prompts)
        self.assertIn("HINGE WRONG TARGET:", all_prompts)
        self.assertIn("本体边缘打胶与铆钉/紧固件打胶是两个不同对象", all_prompts)
        self.assertIn("3M DOUBLE-FACED ADHESIVE TAPE", all_prompts)
        self.assertIn("30,480 没有变成 30.480", all_prompts)
        self.assertTrue(all("统一任务边界" in prompt and "必须按以下字段提取" in prompt and "只返回 JSON" in prompt for prompt in fake.prompts))
        self.assertEqual(len(result["checks"]), 40)
        self.assertEqual(result["metadata"]["provider"], "codex_cli")
        self.assertEqual(result["metadata"]["user_requirements"], "外漆颜色为 RAL 5010")
        self.assertEqual(result["metadata"]["requirements"]["parsed"][0]["field"], "exterior_paint_color")
        self.assertEqual(result["metadata"]["profile"]["specification_pages"], [1])
        self.assertEqual(result["checks"][8]["status"], "extraction_failed")
        self.assertEqual(result["checks"][37]["status"], "pass")
        self.assertEqual(result["checks"][1]["status"], "unreviewable")
        self.assertEqual(result["checks"][9]["status"], "extraction_failed")
        self.assertEqual(result["checks"][10]["status"], "extraction_failed")
        self.assertTrue(any(item["bbox"]["x"] == 0.0 for item in result["checks"][37]["evidence"]))
        self.assertEqual(result["metadata"]["profile"]["drawings"][-1]["role"], "marking")
        self.assertEqual(sum(result["summary"]["counts"].values()), 40)

    def test_low_confidence_never_passes(self) -> None:
        fact = {"check_id": "C31", "attribute": "roof.forming_type", "value": "one_hit_option_detail_present", "unit": "", "present": True, "confidence": 0.5, "page": 1, "role": "roof", "source_text": "ONE HIT", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
        check = evaluate_checks([fact], {"roof"})[30]
        self.assertEqual(check["status"], "extraction_failed")
        self.assertEqual(check["extraction_failure"]["code"], "low_confidence")

        values = {"external_length": 6058, "external_width": 2438, "external_height": 2591, "internal_length": 5898, "internal_width": 2352, "internal_height": 2393, "volume": 33.2}
        facts = [{"check_id": "C09", "attribute": attribute, "value": value, "unit": "m3" if attribute == "volume" else "mm", "present": True, "confidence": 0.5 if role == "general" and attribute == "volume" else 1.0, "page": 1 if role == "specification" else 17, "role": role, "source_text": str(value), "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}} for role in ("specification", "general") for attribute, value in values.items()]
        self.assertEqual(evaluate_checks(facts, {"general"})[8]["status"], "extraction_failed")

    def test_visual_checks_ignore_undeclared_agent_attributes(self) -> None:
        base = {"value": True, "unit": "", "present": True, "confidence": 0.99, "page": 1, "source_text": "unrelated", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
        c20 = evaluate_checks([{**base, "check_id": "C20", "attribute": "unrelated.note", "role": "side"}], {"side"})[19]
        c31 = evaluate_checks([{**base, "check_id": "C31", "attribute": "anything", "role": "roof"}], {"roof"})[30]
        self.assertEqual(c20["status"], "extraction_failed")
        self.assertEqual(c31["status"], "extraction_failed")

    def test_visual_required_fact_false_is_a_finding_not_a_pass(self) -> None:
        base = {"unit": "", "present": False, "confidence": 0.99, "page": 1, "source_text": "explicitly absent", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
        c20 = evaluate_checks([{**base, "check_id": "C20", "attribute": "ventilator.sealant_callout_present", "value": False, "role": "side"}], {"side"})[19]
        c31 = evaluate_checks([{**base, "check_id": "C31", "attribute": "roof.forming_type", "value": "one_hit_option_detail_present", "role": "roof"}], {"roof"})[30]
        self.assertEqual(c20["status"], "finding")
        self.assertEqual(c31["status"], "finding")

    def test_extraction_failures_have_uniform_actionable_context(self) -> None:
        agent_error = evaluate_checks([], set(), [{"page": 18, "role": "door_end", "error": "timeout"}])[16]
        self.assertEqual(agent_error["extraction_failure"]["code"], "agent_error")
        self.assertEqual(agent_error["extraction_failure"]["pages"], [18])
        self.assertTrue(agent_error["extraction_failure"]["retryable"])

        missing_page = evaluate_checks([], set())[16]
        self.assertEqual(missing_page["extraction_failure"]["code"], "missing_page")
        self.assertFalse(missing_page["extraction_failure"]["retryable"])

        missing_fact = evaluate_checks([], {"door_end"})[16]
        self.assertEqual(missing_fact["extraction_failure"]["code"], "incomplete_fact")

    def test_c18_ambiguous_weld_target_requires_review_not_extraction_failure(self) -> None:
        base = {"check_id": "C18", "attribute": "weld_symbol.endpoint_state", "unit": "", "present": True, "confidence": 0.9, "page": 18, "role": "door_end", "bbox": {"x": 0.1, "y": 0.1, "width": 0.2, "height": 0.2}}
        ambiguous = {**base, "value": "ambiguous", "source_text": "weld leader endpoint unclear"}
        self.assertEqual(evaluate_checks([ambiguous], {"door_end"})[17]["status"], "review_required")
        self.assertEqual(evaluate_checks([], {"door_end"})[17]["status"], "review_required")

        on_joint = {**base, "value": "on_joint", "source_text": "weld leader ends on joint"}
        self.assertEqual(evaluate_checks([on_joint], {"door_end"})[17]["status"], "pass")

        blank = {**base, "value": "blank", "source_text": "weld leader ends in blank area"}
        self.assertEqual(evaluate_checks([blank], {"door_end"})[17]["status"], "finding")

        failed = evaluate_checks([], set(), [{"page": 18, "role": "door_end", "error": "timeout"}])[17]
        self.assertEqual(failed["status"], "extraction_failed")

    def test_c01_compares_spec_to_general_and_general_list_to_each_drawing(self) -> None:
        pairs = {
            "general.drawing_no": ("specification", "general", "000A22G1G"),
            "door_end.drawing_no": ("general", "door_end", "000A22G1E"), "door_end.revision": ("general", "door_end", "21A-00"),
            "side.drawing_no": ("general", "side", "000A22G1S"), "side.revision": ("general", "side", "21A-00"),
            "front_end.drawing_no": ("general", "front_end", "000A22G1F"), "front_end.revision": ("general", "front_end", "21A-00"),
            "underframe.drawing_no": ("general", "underframe", "000A22G1B"), "underframe.revision": ("general", "underframe", "21A-00"),
            "roof.drawing_no": ("general", "roof", "000A22G1R"), "roof.revision": ("general", "roof", "21A-00"),
            "marking.drawing_no": ("general", "marking", "000A22G1M"), "marking.revision": ("general", "marking", "21A-00"),
        }
        facts = []
        for attribute, (reference_role, drawing_role, value) in pairs.items():
            for role in (reference_role, drawing_role):
                facts.append({"check_id": "C01", "attribute": attribute, "value": value, "unit": "", "present": True, "confidence": 1.0, "page": 1, "role": role, "source_text": value, "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}})
        roles = {"general", "door_end", "side", "front_end", "underframe", "roof", "marking"}
        self.assertEqual(evaluate_checks(facts, roles)[0]["status"], "pass")
        facts[-1] = {**facts[-1], "value": "23A-00", "source_text": "23A-00"}
        check = evaluate_checks(facts, roles)[0]
        self.assertEqual(check["status"], "finding")
        self.assertIn("marking.revision", check["reason"])

        class GeneralAgent:
            def complete_json(self, prompt: str, jpeg: bytes, label: str) -> dict:
                base = {"check_id": "C01", "unit": "", "present": True, "confidence": 1.0, "source_text": "title block", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
                return {"role": "general", "observations": [
                    {**base, "attribute": "general.drawing_no", "value": "000A22G1G"},
                    {**base, "attribute": "general.revision", "value": "21A-00"},
                ]}

        extracted = _extract_page(GeneralAgent(), 17, b"", "general")["observations"]
        self.assertEqual([fact["attribute"] for fact in extracted], ["general.drawing_no"])

    def test_ambiguous_missing_thickness_is_not_a_finding(self) -> None:
        class ThicknessAgent:
            def complete_json(self, prompt: str, jpeg: bytes, label: str) -> dict:
                base = {"check_id": "C38", "value": "part", "unit": "", "present": False, "confidence": 0.9, "bbox": {"x": 0.1, "y": 0.1, "width": 0.1, "height": 0.1}}
                return {"role": "general", "title": "GENERAL", "observations": [
                    {**base, "attribute": "sheet_metal.thickness_missing", "source_text": "DETAIL E"},
                    {**base, "attribute": "sheet_metal.thickness_missing", "source_text": "SPEC BLANK: PLATE X"},
                ]}

        observations = _extract_page(ThicknessAgent(), 17, b"", "general")["observations"]
        self.assertEqual([item["source_text"] for item in observations], ["SPEC BLANK: PLATE X"])

    def test_ambiguous_wrong_hinge_target_is_not_a_finding(self) -> None:
        class HingeAgent:
            def complete_json(self, prompt: str, jpeg: bytes, label: str) -> dict:
                base = {"check_id": "C17", "attribute": "door_hinge.sealant_target_valid", "value": "hinge_1", "unit": "", "present": False, "confidence": 0.9, "bbox": {"x": 0.1, "y": 0.1, "width": 0.1, "height": 0.1}}
                return {"role": "door_end", "title": "REAR END", "observations": [
                    {**base, "source_text": "SEALING TYP"},
                    {**base, "source_text": "HINGE WRONG TARGET: leader ends on door-frame seam"},
                ]}

        observations = _extract_page(HingeAgent(), 18, b"", "door_end")["observations"]
        self.assertEqual([item["source_text"] for item in observations], ["HINGE WRONG TARGET: leader ends on door-frame seam"])

    def test_dimension_parser_keeps_external_and_internal_values_separate(self) -> None:
        document = fitz.open()
        page = document.new_page()
        page.insert_text((72, 72), "Length 6,058 (0, -6) mm 5,898 (0, -6) mm")
        page.insert_text((72, 92), "Width 2,438 (0, -5) mm 2,352 (0, -5) mm")
        page.insert_text((72, 112), "Height 2,591 (0, -5) mm 2,393 (0, -5) mm")
        facts = extract_specification_facts(document, [1])
        document.close()
        values = {fact["attribute"]: fact["value"] for fact in facts if fact["check_id"] == "C09"}
        self.assertEqual((values["external_length"], values["internal_length"]), (6058, 5898))

    def test_c06_extracts_interior_color_and_marks_exterior_unspecified(self) -> None:
        document = fitz.open()
        page = document.new_page()
        page.insert_text((72, 72), "Exterior Surface Waterborne acrylic topcoat 40 Total : 110")
        page = document.new_page()
        page.insert_text((72, 72), "Interior Surface Waterborne epoxy topcoat, RAL 7035 50 Total: 80")
        facts = extract_specification_facts(document, [1, 2])
        document.close()
        check = evaluate_checks(facts, set())[5]
        self.assertEqual(check["status"], "unreviewable")
        self.assertIn("RAL 7035", check["reason"])
        self.assertIn("外漆未指定", check["reason"])
        self.assertEqual({fact["attribute"]: fact["value"] for fact in facts if fact["check_id"] == "C06"}["exterior_paint_color"], "NOT_SPECIFIED")

        requirements = parse_user_requirements("外漆颜色为 RAL 5010")
        check = evaluate_checks(facts, set(), requirements=requirements["parsed"])[5]
        self.assertEqual(check["status"], "finding")
        self.assertIn("RAL 5010", check["reason"])

    def test_unknown_user_requirement_is_retained_but_not_used(self) -> None:
        requirements = parse_user_requirements("客户要求采用特殊板厚方案")
        self.assertEqual(requirements["parsed"], [])
        self.assertEqual(requirements["unparsed"], ["客户要求采用特殊板厚方案"])

    def test_c07_and_c08_keep_marking_material_and_warranties_distinct(self) -> None:
        document = fitz.open()
        page = document.new_page()
        page.insert_text((72, 72), "Material of marking: 3M, Avery, YCM vinyl film.")
        page = document.new_page()
        page.insert_text((72, 72), "The paint system applied to the container surface shall be guaranteed against")
        page.insert_text((72, 92), "corrosion and paint failure for a period of five (5) years.")
        page = document.new_page()
        page.insert_text((72, 72), "construction, poor workmanship, or defective materials impacting normal use")
        page.insert_text((72, 92), "of containers for a period of two (2) years.")
        page.insert_text((72, 112), "The self-adhesive film decal shall be guaranteed seven (7) years.")
        facts = extract_specification_facts(document, [1, 2, 3])
        document.close()

        values = {fact["attribute"]: fact["value"] for fact in facts if fact["check_id"] in {"C07", "C08"}}
        self.assertEqual(values["marking.material.allowed_brands"], ["3M", "AVERY", "YCM"])
        self.assertEqual((values["warranty.paint_years"], values["warranty.construction_and_defective_materials_years"], values["warranty.self_adhesive_film_decal_years"]), (5, 2, 7))
        checks = evaluate_checks(facts, {"marking"})
        self.assertEqual(checks[6]["status"], "unreviewable")
        self.assertIn("双面胶带不属于贴膜材质", checks[6]["reason"])
        self.assertEqual(checks[7]["status"], "pass")
        self.assertIn("油漆 5 年、商标自粘膜 7 年", checks[7]["reason"])

        base = {"check_id": "C07", "unit": "", "present": True, "confidence": 1.0, "page": 23, "role": "marking", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
        adhesive_tape = facts + [
            {**base, "attribute": "marking.material.actual_brand", "value": "3M", "source_text": "3M DOUBLE-FACED ADHESIVE TAPE"},
            {**base, "attribute": "marking.material.actual_type", "value": "DOUBLE-FACED ADHESIVE TAPE", "source_text": "3M DOUBLE-FACED ADHESIVE TAPE"},
        ]
        self.assertEqual(evaluate_checks(adhesive_tape, {"marking"})[6]["status"], "finding")

    def test_c10_compares_tare_stacking_and_floor_strength(self) -> None:
        base = {"check_id": "C10", "present": True, "confidence": 1.0, "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
        facts = [
            {**base, "attribute": "tare", "value": 2100, "unit": "kg", "page": 5, "role": "specification", "source_text": "Tare Weight (±2%) 2,100 kg"},
            {**base, "attribute": "tare.tolerance_percent", "value": 2, "unit": "%", "page": 5, "role": "specification", "source_text": "Tare Weight (±2%)"},
            {**base, "attribute": "stacking_test_load", "value": 97200, "unit": "kg/post", "page": 13, "role": "specification", "source_text": "97,200kg/post"},
            {**base, "attribute": "stacking_test_load.basis", "value": "per_post", "unit": "", "page": 13, "role": "specification", "source_text": "97,200kg/post"},
            {**base, "attribute": "floor_strength", "value": 7260, "unit": "kg", "page": 13, "role": "specification", "source_text": "Truck Load: 7,260 kg"},
            {**base, "attribute": "tare", "value": 2100, "unit": "kg", "page": 17, "role": "general", "source_text": "TARE WEIGHT 2100 KGS"},
            {**base, "attribute": "tare", "value": 4630, "unit": "lb", "page": 17, "role": "general", "source_text": "TARE WEIGHT 4630 LBS"},
            {**base, "attribute": "stacking_test_load", "value": 97200, "unit": "kg", "page": 17, "role": "general", "source_text": "STACKING TEST LOAD 97200 KGS"},
            {**base, "attribute": "stacking_test_load", "value": 214290, "unit": "lb", "page": 17, "role": "general", "source_text": "STACKING TEST LOAD 214290 LBS"},
            {**base, "attribute": "floor_strength", "value": 7260, "unit": "kg", "page": 17, "role": "general", "source_text": "FLOOR STRENGTH 7260 KGS"},
            {**base, "attribute": "floor_strength", "value": 16000, "unit": "lb", "page": 17, "role": "general", "source_text": "FLOOR STRENGTH 16000 LBS"},
        ]
        check = evaluate_checks(facts, {"general"})[9]
        self.assertEqual(check["status"], "pass")
        self.assertIn("总图未显式标注 /post", check["reason"])
        broken = [{**fact, "value": 7000} if fact["role"] == "general" and fact["attribute"] == "floor_strength" and fact["unit"] == "kg" else fact for fact in facts]
        self.assertEqual(evaluate_checks(broken, {"general"})[9]["status"], "finding")

    def test_c11_compares_component_layouts_without_counting_all_screws(self) -> None:
        base = {"check_id": "C11", "unit": "", "present": True, "confidence": 1.0, "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
        facts = []

        def add(attribute: str, value, roles: tuple[str, ...], unit: str = "") -> None:
            for role in roles:
                facts.append({**base, "attribute": attribute, "value": value, "unit": unit, "page": 1, "role": role, "source_text": f"{attribute}={value}"})

        add("locking_rods.left_door_count", 2, ("specification", "general", "door_end"), "pcs")
        add("locking_rods.right_door_count", 2, ("specification", "general", "door_end"), "pcs")
        add("locking_rods.total_count", 4, ("specification", "general", "door_end"), "pcs")
        add("locking_rods.horizontal_spacing", "420|340|420", ("general", "door_end"), "mm")
        add("ventilator.quantity_per_side", 1, ("specification", "general", "side"), "pcs/side")
        add("ventilator.longitudinal_position", "front_end", ("specification", "general", "side"))
        add("floor_screw.end_row_count", 6, ("specification",), "pcs/row")
        add("floor_screw.other_row_count", 4, ("specification",), "pcs/row")
        add("floor_screw.end_and_joint_rows_reinforced", True, ("general", "underframe"))
        add("floor_screw.middle_rows_regular", True, ("general", "underframe"))
        roles = {"general", "door_end", "side", "underframe"}
        check = evaluate_checks(facts, roles)[10]
        self.assertEqual(check["status"], "pass")
        self.assertIn("说明书约束为端排 6、普通排 4", check["reason"])
        broken = [{**fact, "value": "rear_end"} if fact["role"] == "side" and fact["attribute"] == "ventilator.longitudinal_position" else fact for fact in facts]
        self.assertEqual(evaluate_checks(broken, roles)[10]["status"], "finding")
        counted_wrong = facts + [
            {**base, "attribute": "floor_screw.end_row_count", "value": 5, "unit": "pcs/row", "page": 21, "role": "underframe", "source_text": "five visible screw points"},
            {**base, "attribute": "floor_screw.other_row_count", "value": 3, "unit": "pcs/row", "page": 21, "role": "underframe", "source_text": "three visible screw points"},
        ]
        self.assertEqual(evaluate_checks(counted_wrong, roles)[10]["status"], "finding")

    def test_c15_distinguishes_visual_gasket_profile_from_retainer_material(self) -> None:
        document = fitz.open()
        page = document.new_page()
        page.insert_text((72, 72), 'The black door seal gaskets are of "J-C" type EPDM rubber.')
        page.insert_text((72, 92), 'They use stainless steel rivets and ABS (or SUS304) retainer strips.')
        spec = extract_specification_facts(document, [1])
        document.close()
        values = {fact["attribute"]: fact["value"] for fact in spec if fact["check_id"] == "C15"}
        self.assertEqual(values["door_gasket.type"], "J-C")
        self.assertEqual(values["gasket_retainer.allowed_materials"], ["ABS", "SUS304"])

        base = {"check_id": "C15", "unit": "", "present": True, "confidence": 0.95, "page": 18, "role": "door_end", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
        actual = [
            {**base, "attribute": "door_gasket.material", "value": "EPDM", "source_text": "DOOR GASKET E100007 EPDM"},
            {**base, "attribute": "door_gasket.large_bulb_profile_visible", "value": True, "source_text": "VISUAL PROFILE: C-C bulged wrapping gasket profile"},
            {**base, "attribute": "gasket_retainer.horizontal.material", "value": "ABS", "source_text": "GASKET RETAINER-H E110001 ABS"},
            {**base, "attribute": "gasket_retainer.vertical.material", "value": "ABS", "source_text": "GASKET RETAINER-V E120004 ABS"},
            {**base, "attribute": "gasket_retainer.option_material", "value": "SUS304", "source_text": "OPTION: SUS304"},
        ]
        check = evaluate_checks(spec + actual, {"door_end"})[14]
        self.assertEqual(check["status"], "pass")
        self.assertIn("非文字标注", check["reason"])
        flat = [{**fact, "value": False} if fact.get("attribute") == "door_gasket.large_bulb_profile_visible" else fact for fact in actual]
        self.assertEqual(evaluate_checks(spec + flat, {"door_end"})[14]["status"], "finding")

    def test_c19_uses_independent_bom_assembly_and_visual_rear_lashing_counts(self) -> None:
        document = fitz.open()
        page = document.new_page()
        page.insert_text((72, 72), "Locking bars treatment: Hot-Dipped galvanized (75 Microns)")
        page.insert_text((72, 92), "Lashing rods Qty. / Each rear corner post: 3, Total: 6")
        page.insert_text((72, 112), "Lashing bar, lashing ring SS400, Electro zinc plated")
        spec = extract_specification_facts(document, [1])
        document.close()
        base = {"check_id": "C19", "unit": "", "present": True, "confidence": 0.98, "page": 18, "role": "door_end", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
        actual = [
            {**base, "attribute": "locking_device.supply_form", "value": "assembly", "source_text": "31 LOCKING DEVICE E500001 HDG GP 1"},
            {**base, "attribute": "locking_device.item_no", "value": 31, "source_text": "31 LOCKING DEVICE"},
            {**base, "attribute": "locking_device.drawing_no", "value": "E500001", "source_text": "LOCKING DEVICE E500001"},
            {**base, "attribute": "locking_device.treatment", "value": "HDG", "source_text": "LOCKING DEVICE HDG"},
            {**base, "attribute": "locking_device.spec", "value": "GP", "source_text": "LOCKING DEVICE GP"},
            {**base, "attribute": "locking_device.quantity", "value": 1, "unit": "assembly", "source_text": "LOCKING DEVICE QTY 1"},
            {**base, "attribute": "rear_lashing_rod.left_count", "value": 3, "unit": "pcs", "source_text": "VISUAL: left rear post 3 rods"},
            {**base, "attribute": "rear_lashing_rod.right_count", "value": 3, "unit": "pcs", "source_text": "VISUAL: right rear post 3 rods"},
            {**base, "attribute": "rear_lashing_rod.total_count", "value": 6, "unit": "pcs", "source_text": "VISUAL: total 6 rods"},
            {**base, "attribute": "rear_lashing_rod.drawing_no", "value": "E020001", "source_text": "LASHING ROD E020001"},
            {**base, "attribute": "rear_lashing_rod.material", "value": "SS400", "source_text": "SS400,ZINC PLATED"},
            {**base, "attribute": "rear_lashing_rod.treatment", "value": "ZINC_PLATED", "source_text": "SS400,ZINC PLATED"},
            {**base, "attribute": "rear_lashing_rod.spec", "value": "Φ12x58", "source_text": "Φ12x58"},
            {**base, "attribute": "rear_lashing_rod.quantity", "value": 6, "unit": "pcs", "source_text": "LASHING ROD QTY 6"},
        ]
        check = evaluate_checks(spec + actual, {"door_end"})[18]
        self.assertEqual(check["status"], "pass")
        self.assertIn("安装紧固件不视为散件", check["reason"])
        parts = [{**fact, "value": "parts"} if fact.get("attribute") == "locking_device.supply_form" else fact for fact in actual]
        self.assertEqual(evaluate_checks(spec + parts, {"door_end"})[18]["status"], "finding")

    def test_c28_is_not_applicable_when_20gp_has_no_gooseneck_object(self) -> None:
        document = fitz.open()
        page = document.new_page()
        page.insert_text((72, 72), "Technical Specification For 20' x 8' x 8'6\" ISO Type Dry Cargo Steel Container")
        spec = extract_specification_facts(document, [1])
        document.close()
        base = {"check_id": "C28", "unit": "", "present": True, "confidence": 0.96, "page": 21, "role": "underframe", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
        absent = [
            {**base, "attribute": "gooseneck_tunnel.present", "value": False, "source_text": "ABSENCE CHECK: plan view has no GOOSENECK TUNNEL"},
            {**base, "attribute": "gooseneck_floor_angle.present", "value": False, "source_text": "ABSENCE CHECK: BOM contains FLOOR CENTER RAIL but no GOOSENECK FLOOR ANGLE"},
        ]
        check = evaluate_checks(spec + absent, {"underframe"})[27]
        self.assertEqual(check["status"], "not_applicable")
        self.assertIn("不能解释为“无需海绵条”", check["reason"])
        present = [{**fact, "value": True} for fact in absent]
        self.assertEqual(evaluate_checks(spec + present, {"underframe"})[27]["status"], "unreviewable")

    def test_c29_requires_dimension_marks_instead_of_treating_bom_spec_as_a_mark(self) -> None:
        document = fitz.open()
        page = document.new_page()
        page.insert_text((72, 72), "The crossmembers use some large one with three 4.0 mm thick webs.")
        page.insert_text((72, 92), "Small one: 122 x 45 x 45 x 4.0 mm")
        page.insert_text((72, 112), "Large one: 122 x 75 x 45 x 4.0 mm")
        spec = extract_specification_facts(document, [1])
        document.close()
        base = {"check_id": "C29", "unit": "", "present": True, "confidence": 0.99, "page": 21, "role": "underframe", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
        actual = []
        for prefix, drawing_no, quantity in (("crossmember", "B080101", 12), ("wide_crossmember", "B070101", 2), ("wide_crossmember_web", "B150101", 6)):
            actual.extend([
                {**base, "attribute": f"{prefix}.drawing_no", "value": drawing_no, "source_text": f"{prefix} {drawing_no}"},
                {**base, "attribute": f"{prefix}.thickness", "value": 4, "unit": "mm", "source_text": f"{prefix} 4 mm"},
                {**base, "attribute": f"{prefix}.quantity", "value": quantity, "unit": "pcs", "source_text": f"{prefix} QTY {quantity}"},
            ])
        actual.append({**base, "attribute": "short_wide_crossmember.mapping_status", "value": "not_identified", "source_text": "ABSENCE CHECK: no SHORT WIDE CROSSMEMBER BOM row"})
        bom_only = evaluate_checks(spec + actual, {"underframe"})[28]
        self.assertEqual(bom_only["status"], "review_required")
        self.assertIn("尺寸箭头", bom_only["reason"])

        for prefix in ("crossmember", "wide_crossmember", "wide_crossmember_web"):
            actual.append({**base, "attribute": f"{prefix}.dimension_thickness", "value": 4, "unit": "mm", "source_text": f"DIMENSION MARK: {prefix} opposing arrows 4"})
        check = evaluate_checks(spec + actual, {"underframe"})[28]
        self.assertEqual(check["status"], "pass")
        self.assertIn("不做名称猜测", check["reason"])
        wrong = [{**fact, "value": 5} if fact.get("attribute") == "wide_crossmember.dimension_thickness" else fact for fact in actual]
        self.assertEqual(evaluate_checks(spec + wrong, {"underframe"})[28]["status"], "finding")
        absent = [{**fact, "present": False} if fact.get("attribute") == "wide_crossmember.dimension_thickness" else fact for fact in actual]
        self.assertEqual(evaluate_checks(spec + absent, {"underframe"})[28]["status"], "review_required")
        conflicting = actual + [{**base, "attribute": "wide_crossmember.dimension_thickness", "value": 5, "unit": "mm", "source_text": "DIMENSION MARK: second linked mark 5"}]
        self.assertEqual(evaluate_checks(spec + conflicting, {"underframe"})[28]["status"], "review_required")

    def test_c30_compares_floor_screw_rules_and_both_pp_support_zones(self) -> None:
        document = fitz.open()
        page = document.new_page()
        page.insert_text((72, 72), "Screws: M8 x 45 x 16(head), Electro zinc plated")
        page.insert_text((72, 92), "Screws' Qty.: 6 Pcs/end row, 4 Pcs/other")
        spec = extract_specification_facts(document, [1])
        document.close()
        values = {fact["attribute"]: fact["value"] for fact in spec if fact["check_id"] == "C30"}
        self.assertEqual(values, {
            "floor_screw.spec": "M8x45xΦ16(head)",
            "floor_screw.end_row_count": 6,
            "floor_screw.other_row_count": 4,
        })

        base = {"check_id": "C30", "unit": "", "present": True, "confidence": 0.98, "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
        front = [
            {**base, "page": 20, "role": "front_end", "attribute": "front_floor_support.left.present", "value": True, "source_text": "FRONT FLOOR SUPPORT (LEFT) F240102 PP 166x151x51 QTY 1"},
            {**base, "page": 20, "role": "front_end", "attribute": "front_floor_support.left.material", "value": "PP", "source_text": "FRONT FLOOR SUPPORT (LEFT) F240102 PP"},
            {**base, "page": 20, "role": "front_end", "attribute": "front_floor_support.right.present", "value": True, "source_text": "FRONT FLOOR SUPPORT (RIGHT) F241002 PP 166x151x51 QTY 1"},
            {**base, "page": 20, "role": "front_end", "attribute": "front_floor_support.right.material", "value": "PP", "source_text": "FRONT FLOOR SUPPORT (RIGHT) F241002 PP"},
        ]
        underframe = [
            {**base, "page": 21, "role": "underframe", "attribute": "floor_screw.spec", "value": "M8x45xΦ16(head)", "source_text": "SELF-TAPPING SCREW M8x45xΦ16(HEAD)"},
            {**base, "page": 21, "role": "underframe", "attribute": "floor_screw.total_quantity", "value": 200, "unit": "pcs", "source_text": "SELF-TAPPING SCREW QTY 200"},
            {**base, "page": 21, "role": "underframe", "attribute": "floor_screw.end_row_count", "value": 6, "unit": "pcs/row", "source_text": "5x210=1050; VISUAL: 6 screw centers"},
            {**base, "page": 21, "role": "underframe", "attribute": "floor_screw.other_row_count", "value": 4, "unit": "pcs/row", "source_text": "3x350=1050; VISUAL: 4 screw centers"},
            {**base, "page": 21, "role": "underframe", "attribute": "front_end.screw_pattern_modified_near_corners", "value": True, "source_text": "FRONT END corner offsets 128/132"},
            {**base, "page": 21, "role": "underframe", "attribute": "front_end.screw_overlaps_left_support", "value": False, "source_text": "NO-SCREW ZONE CLEAR: left front support reserve is clear"},
            {**base, "page": 21, "role": "underframe", "attribute": "front_end.screw_overlaps_right_support", "value": False, "source_text": "NO-SCREW ZONE CLEAR: right front support reserve is clear"},
        ]
        check = evaluate_checks(spec + front + underframe, {"front_end", "underframe"})[29]
        self.assertEqual(check["status"], "pass")
        self.assertIn("端排 6 颗、普通排 4 颗", check["reason"])
        partial = [fact for fact in underframe if not fact["attribute"].startswith("front_end.")]
        partial_check = evaluate_checks(spec + front + partial, {"front_end", "underframe"})[29]
        self.assertEqual(partial_check["status"], "extraction_failed")
        self.assertIn("端排 6/普通排 4 的排布已核实", partial_check["reason"])
        self.assertIn("避让待人工复核", partial_check["reason"])
        overlap = [{**fact, "value": True, "source_text": "SCREW OVERLAP: right screw center inside support reserve"} if fact.get("attribute") == "front_end.screw_overlaps_right_support" else fact for fact in underframe]
        self.assertEqual(evaluate_checks(spec + front + overlap, {"front_end", "underframe"})[29]["status"], "finding")

    def test_c30_rejects_unsubstantiated_no_overlap_observation(self) -> None:
        class UnderframeAgent:
            def complete_json(self, prompt: str, jpeg: bytes, label: str) -> dict:
                base = {"check_id": "C30", "unit": "", "present": True, "confidence": 0.95, "bbox": {"x": 0.1, "y": 0.1, "width": 0.2, "height": 0.2}}
                return {"role": "underframe", "observations": [
                    {**base, "attribute": "front_end.screw_overlaps_left_support", "value": False, "source_text": "looks clear"},
                    {**base, "attribute": "front_end.screw_overlaps_right_support", "value": False, "source_text": "NO-SCREW ZONE CLEAR: right reserve boundary and nearest screw are visible"},
                ]}

        observations = _extract_page(UnderframeAgent(), 21, b"", "underframe")["observations"]
        self.assertEqual([item["attribute"] for item in observations], ["front_end.screw_overlaps_right_support"])

    def test_c37_uses_semantic_stacking_derivation_and_unit_conversion(self) -> None:
        document = fitz.open()
        page = document.new_page()
        page.insert_text((72, 72), "Maximum Gross Weight 30,480 kg")
        page = document.new_page()
        page.insert_text((72, 72), "Stacking Testing load: 97,200 kg/post")
        page = document.new_page()
        page.insert_text((72, 72), "Rigidity (Transverse) Test Force: 15,240 kg (150 kn)")
        spec = extract_specification_facts(document, [1, 2, 3])
        document.close()
        spec_values = {(fact["attribute"], fact["unit"]): fact["value"] for fact in spec if fact["check_id"] == "C37"}
        self.assertEqual(spec_values[("max_gross", "kg")], 30480)
        self.assertEqual(spec_values[("stacking_test_load", "kg/post")], 97200)
        self.assertEqual(spec_values[("transverse_racking_test_force", "kN")], 150)

        base = {"check_id": "C37", "present": True, "confidence": 0.99, "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
        general = [
            {**base, "role": "general", "page": 17, "attribute": "max_gross", "value": 30480, "unit": "kg", "source_text": "MAX GROSS WEIGHT 30480 KGS"},
            {**base, "role": "general", "page": 17, "attribute": "max_gross", "value": 67200, "unit": "lb", "source_text": "MAX GROSS WEIGHT 67200 LBS"},
            {**base, "role": "general", "page": 17, "attribute": "stacking_test_load", "value": 97200, "unit": "kg", "source_text": "STACKING TEST LOAD 97200 KGS"},
            {**base, "role": "general", "page": 17, "attribute": "stacking_test_load", "value": 214290, "unit": "lb", "source_text": "STACKING TEST LOAD 214290 LBS"},
        ]
        marking = [
            {**base, "role": "marking", "page": 23, "attribute": "csc.object_id", "value": "CSC_SAFETY_APPROVAL", "unit": "", "source_text": "CSC SAFETY APPROVAL"},
            {**base, "role": "marking", "page": 23, "attribute": "csc.maximum_operating_gross_mass", "value": 30480, "unit": "kg", "source_text": "MAXIMUM OPERATING GROSS MASS 30,480 kg"},
            {**base, "role": "marking", "page": 23, "attribute": "csc.maximum_operating_gross_mass", "value": 67200, "unit": "lb", "source_text": "MAXIMUM OPERATING GROSS MASS 67,200 lbs"},
            {**base, "role": "marking", "page": 23, "attribute": "csc.allowable_stacking_load_1_8g", "value": 216000, "unit": "kg", "source_text": "ALLOWABLE STACKING LOAD FOR 1.8G 216,000 kg"},
            {**base, "role": "marking", "page": 23, "attribute": "csc.allowable_stacking_load_1_8g", "value": 476190, "unit": "lb", "source_text": "ALLOWABLE STACKING LOAD FOR 1.8G 476,190 lbs"},
            {**base, "role": "marking", "page": 23, "attribute": "csc.transverse_racking_test_force", "value": 150000, "unit": "N", "source_text": "TRANSVERSE RACKING TEST FORCE 150,000 newtons"},
        ]
        check = evaluate_checks(spec + general + marking, {"general", "marking"})[36]
        self.assertEqual(check["status"], "pass")
        self.assertIn("97,200 kg/post × 4 ÷ 1.8 = 216,000 kg", check["reason"])
        wrong = [{**fact, "value": 97200} if fact["attribute"] == "csc.allowable_stacking_load_1_8g" and fact["unit"] == "kg" else fact for fact in marking]
        self.assertEqual(evaluate_checks(spec + general + wrong, {"general", "marking"})[36]["status"], "finding")
        absent = [{**fact, "present": False} if fact["attribute"] == "csc.allowable_stacking_load_1_8g" and fact["unit"] == "kg" else fact for fact in marking]
        self.assertEqual(evaluate_checks(spec + general + absent, {"general", "marking"})[36]["status"], "extraction_failed")
        conflicting = marking + [{**marking[3], "value": 200000, "source_text": "ALLOWABLE STACKING LOAD FOR 1.8G 200,000 kg"}]
        self.assertEqual(evaluate_checks(spec + general + conflicting, {"general", "marking"})[36]["status"], "review_required")

    def test_summary_is_derived_only_from_rule_results(self) -> None:
        class MaliciousSummary:
            def complete_text_json(self, prompt: str) -> dict:
                return {"headline": "全部合格", "issues": [], "evidence_pages": [999], "issue_order": ["C20"]}

        check = {"check_id": "C20", "title": "通风器打胶", "status": "finding", "reason": "未找到标注", "evidence": [{"page": 19}]}
        summary = summarize_checks(MaliciousSummary(), [check])
        self.assertEqual(summary["issues"][0]["check_id"], "C20")
        self.assertEqual(summary["issues"][0]["evidence_pages"], [19])
        self.assertNotEqual(summary["headline"], "全部合格")

    def test_c38_and_c39_require_complete_per_role_coverage(self) -> None:
        roles = {"general", "door_end", "side", "front_end", "underframe", "roof", "marking"}
        base = {"unit": "", "present": True, "confidence": 0.95, "page": 17, "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
        thin_facts = [
            {**base, "check_id": check_id, "attribute": f"{check_id}.complete", "value": True, "role": role, "source_text": check_id}
            for check_id, required_roles in (("C38", roles), ("C39", roles - {"roof"}))
            for role in required_roles
        ]
        checks = evaluate_checks(thin_facts, roles)
        self.assertEqual(checks[37]["status"], "review_required")
        self.assertEqual(checks[38]["status"], "review_required")

    def test_c38_zero_object_closure_and_false_coverage_never_pass(self) -> None:
        roles = {"general", "door_end", "side", "front_end", "underframe", "roof", "marking"}
        facts = []
        for role in roles:
            base = {"check_id": "C38", "unit": "", "present": True, "confidence": 0.99, "page": 17, "role": role, "source_text": f"COVERAGE: {role}", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}}
            facts.extend([
                {**base, "attribute": "sheet_metal.coverage_complete", "value": True},
                {**base, "attribute": "sheet_metal.object_count", "value": 0},
                {**base, "attribute": "sheet_metal.checked_count", "value": 0},
            ])
        self.assertEqual(evaluate_checks(facts, roles)[37]["status"], "review_required")
        facts[0] = {**facts[0], "present": False}
        self.assertEqual(evaluate_checks(facts, roles)[37]["status"], "review_required")

    def test_irrelevant_page_fact_does_not_pollute_comparison(self) -> None:
        values = {"external_length": 6058, "external_width": 2438, "external_height": 2591, "internal_length": 5898, "internal_width": 2352, "internal_height": 2393, "volume": 33.2}
        facts = [{"check_id": "C09", "attribute": attribute, "value": value, "unit": "m3" if attribute == "volume" else "mm", "present": True, "confidence": 1.0, "page": 1 if role == "specification" else 17, "role": role, "source_text": str(value), "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}} for role in ("specification", "general") for attribute, value in values.items()]
        facts.append({"check_id": "C09", "attribute": "volume", "value": 99, "unit": "m3", "present": True, "confidence": 1.0, "page": 23, "role": "marking", "source_text": "99 CU.M", "bbox": {"x": 0, "y": 0, "width": 1, "height": 1}})
        check = evaluate_checks(facts, {"general", "marking"})[8]
        self.assertEqual(check["status"], "pass")

    def test_rejects_pdf_without_text_specification(self) -> None:
        document = fitz.open()
        document.new_page()
        page = document.new_page()
        page.insert_text((72, 72), "TITLE: GENERAL ARRANGEMENT")
        data = document.tobytes()
        document.close()
        with self.assertRaisesRegex(ValueError, "text layer"):
            validate_pdf(data)


if __name__ == "__main__":
    unittest.main()
