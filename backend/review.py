from __future__ import annotations

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

import pymupdf as fitz

from .checks import CHECKLIST_VERSION, CHECKS, COMPLETENESS_TARGETS, DRAWING_ROLES, PAGE_AGGREGATE_CHECK_IDS
from .codex_cli import CodexCliClient
from .prompts import CROSS_PAGE_AGENT_PROMPT, PAGE_AGENT_PROMPTS, PAGE_DECISION_PROMPT
from .review_rules import REQUIRED_ATTRIBUTES, ROLE_LABELS, VISUAL_ATTRIBUTES, evaluate_checks


MAX_PDF_BYTES = 5 * 1024 * 1024
TITLE_PATTERNS = (
    ("general", re.compile(r"GENERAL\s+ARRANGEMENT|总\s*图", re.I)),
    ("door_end", re.compile(r"REAR\s+END\s+ASSEMBLY|DOOR\s+END|门\s*端", re.I)),
    ("side", re.compile(r"SIDE\s+WALL\s+ASSEMBLY|侧\s*板", re.I)),
    ("front_end", re.compile(r"FRONT\s+END\s+ASSEMBLY|前\s*端", re.I)),
    ("underframe", re.compile(r"BASE\s+ASSEMBLY|UNDERFRAME|底\s*架", re.I)),
    ("roof", re.compile(r"ROOF\s+ASSEMBLY|顶\s*板", re.I)),
    ("marking", re.compile(r"MARKING\s+ARRANGEMENT|商\s*标", re.I)),
)
AGENT_STATUSES = {"pass", "finding", "review_required", "not_applicable", "extraction_failed", "unreviewable"}
SPECIFICATION_CHECK_DEPENDENCIES = {
    "C16": {"C06"},
    "C33": {"C06"},
}


def _drawing_roles(definition: dict) -> tuple[str, ...]:
    return tuple(role for role in definition["roles"] if role != "specification")


PAGE_CHECKS_BY_ROLE = {
    role: tuple(
        item for item in CHECKS
        if _drawing_roles(item) == (role,)
        or item["check_id"] in PAGE_AGGREGATE_CHECK_IDS and role in _drawing_roles(item)
    )
    for role in DRAWING_ROLES
}
CROSS_PAGE_CHECKS = tuple(
    item for item in CHECKS
    if len(_drawing_roles(item)) > 1 and item["check_id"] not in PAGE_AGGREGATE_CHECK_IDS
)

COMPLETENESS_FACTS = {
    "C38": ("sheet_metal.thickness_mark_present", "sheet_metal.object_count", "sheet_metal.checked_count", "sheet_metal.coverage_complete"),
    "C39": ("sealant.annotation_present", "sealant.target_count", "sealant.checked_count", "sealant.coverage_complete"),
    "C40": ("weld.annotation_present", "weld.target_count", "weld.checked_count", "weld.coverage_complete"),
}

COMPLETENESS_SOURCE_PREFIXES = {
    "C38": ("THICKNESS MARK:", "MISSING THICKNESS:"),
    "C39": ("SEALANT MARK:", "MISSING SEALANT:"),
    "C40": ("WELD MARK:", "MISSING WELD:"),
}


def parse_user_requirements(text: str) -> dict[str, list[dict] | list[str]]:
    patterns = (
        ("exterior_paint_color", re.compile(r"(?:外(?:表面|面)?漆|exterior(?:\s+paint)?)(?:\s*(?:颜色|colou?r))?\s*(?:为|是|=|:|：|要求)?\s*(RAL\s*\d{4})", re.I)),
        ("interior_paint_color", re.compile(r"(?:内(?:表面|面)?漆|interior(?:\s+paint)?)(?:\s*(?:颜色|colou?r))?\s*(?:为|是|=|:|：|要求)?\s*(RAL\s*\d{4})", re.I)),
    )
    parsed: list[dict] = []
    unparsed: list[str] = []
    for statement in (part.strip() for part in re.split(r"[\r\n;；]+", text) if part.strip()):
        matched = False
        for field, pattern in patterns:
            for match in pattern.finditer(statement):
                parsed.append({
                    "check_id": "C06",
                    "field": field,
                    "operator": "equals",
                    "value": re.sub(r"\s+", " ", match.group(1).upper()),
                    "source_text": statement,
                })
                matched = True
        if not matched:
            unparsed.append(statement)
    return {"parsed": parsed, "unparsed": unparsed}


def validate_pdf(data: bytes) -> None:
    if len(data) > MAX_PDF_BYTES:
        raise ValueError("PDF must be 5 MB or smaller")
    if not data.startswith(b"%PDF-"):
        raise ValueError("Only PDF files are supported")
    try:
        with fitz.open(stream=data, filetype="pdf") as document:
            inspect_document(document)
    except (fitz.FileDataError, fitz.EmptyFileError) as exc:
        raise ValueError("Invalid PDF") from exc


def _role_from_text(text: str) -> str | None:
    # A general-arrangement page lists every component drawing, so its own title wins.
    # Requiring a title block avoids treating component names in specification prose as drawings.
    if "TITLE:" not in text.upper() and "图名" not in text:
        return None
    for role, pattern in TITLE_PATTERNS:
        if pattern.search(text):
            return role
    return None


def inspect_document(document: fitz.Document) -> dict[str, Any]:
    if document.page_count > 30:
        raise ValueError("PDF must have 30 pages or fewer")
    texts = [page.get_text("text").strip() for page in document]
    first_drawing = next((index for index, text in enumerate(texts) if _role_from_text(text)), None)
    if first_drawing is None or first_drawing == 0:
        raise ValueError("Unsupported template: specification and drawing pages were not found")
    if any(len(text) < 20 for text in texts[:first_drawing]):
        raise ValueError("Unsupported PDF: specification pages must contain a text layer")
    return {
        "specification_pages": list(range(1, first_drawing + 1)),
        "drawing_indexes": list(range(first_drawing, len(document))),
        "texts": texts,
    }


def extract_specification_markdown(document: fitz.Document, pages: list[int]) -> str:
    sections = ["# Specification", ""]
    for page_number in pages:
        sections.extend((f"## Page {page_number}", "", document[page_number - 1].get_text("text").strip(), ""))
    return "\n".join(sections).rstrip() + "\n"


def _specification_pages_for_checks(checks: tuple[dict, ...], facts: list[dict]) -> list[int]:
    check_ids = {item["check_id"] for item in checks}
    for check_id in tuple(check_ids):
        check_ids.update(SPECIFICATION_CHECK_DEPENDENCIES.get(check_id, ()))
    return sorted({fact["page"] for fact in facts if fact["check_id"] in check_ids and fact["role"] == "specification"})


def _agent_specification(markdown: str, user_requirements: str) -> str:
    if user_requirements.strip():
        return markdown + f"\n# User Requirements\n\n{user_requirements.strip()}\n"
    return markdown


def _bbox(rect: fitz.Rect, page: fitz.Page) -> dict[str, float]:
    width, height = page.rect.width, page.rect.height
    return {
        "x": round(max(0.0, min(1.0, rect.x0 / width)), 6),
        "y": round(max(0.0, min(1.0, rect.y0 / height)), 6),
        "width": round(max(0.0, min(1.0, rect.width / width)), 6),
        "height": round(max(0.0, min(1.0, rect.height / height)), 6),
    }


def _safe_bbox(value: Any) -> dict[str, float]:
    if not isinstance(value, dict):
        value = {}
    x = max(0.0, min(1.0, float(value.get("x", 0) or 0)))
    y = max(0.0, min(1.0, float(value.get("y", 0) or 0)))
    width = max(0.0, min(1.0 - x, float(value.get("width", 0) or 0)))
    height = max(0.0, min(1.0 - y, float(value.get("height", 0) or 0)))
    return {"x": round(x, 6), "y": round(y, 6), "width": round(width, 6), "height": round(height, 6)}


def _text_fact(page: fitz.Page, check_id: str, attribute: str, match: re.Match[str], value: Any, unit: str = "") -> dict:
    source = match.group(0).strip()
    rectangles = page.search_for(source)
    return {
        "check_id": check_id,
        "attribute": attribute,
        "value": value,
        "unit": unit,
        "present": True,
        "confidence": 1.0,
        "page": page.number + 1,
        "role": "specification",
        "source_text": source,
        "bbox": _bbox(rectangles[0], page) if rectangles else {"x": 0, "y": 0, "width": 1, "height": 1},
    }


def extract_specification_facts(document: fitz.Document, pages: list[int]) -> list[dict]:
    facts: list[dict] = []
    patterns = (
        ("general.drawing_no", re.compile(r"Drawing\s+No\.\s*:\s*([A-Z0-9-]+)", re.I), "C01", ""),
        ("volume", re.compile(r"Inside\s+Cubic\s+Capacity\s+([\d.]+)\s*cu\.m", re.I), "C09", "m3"),
        ("max_gross", re.compile(r"Maximum\s+Gross\s+Weight[^\d]{0,30}([\d,]+)\s*kg", re.I), "C35", "kg"),
        ("tare", re.compile(r"Tare\s+Weight(?:\s*\([^)]*\))?\s*\.*\s*([\d,]+)\s*kg", re.I), "C10", "kg"),
        ("tare", re.compile(r"Tare\s+Weight(?:\s*\([^)]*\))?[\s\S]{0,80}?([\d,]+)\s*lbs", re.I), "C10", "lb"),
        ("stacking_test_load", re.compile(r"Stacking[\s\S]{0,260}?([\d,]+)\s*kg\s*/\s*post", re.I), "C10", "kg/post"),
        ("floor_strength", re.compile(r"Floor\s+Strength[\s\S]{0,160}?Truck\s+Load\s*:\s*([\d,]+)\s*kg", re.I), "C10", "kg"),
        ("payload", re.compile(r"Maximum\s+Payload[^\d]{0,30}([\d,]+)\s*kg", re.I), "C35", "kg"),
    )
    for page_number in pages:
        page = document[page_number - 1]
        text = page.get_text("text")
        for attribute, pattern, check_id, unit in patterns:
            match = pattern.search(text)
            if not match:
                continue
            raw = match.group(1).replace(",", "")
            value: Any = float(raw) if re.fullmatch(r"\d+\.\d+", raw) else int(raw) if raw.isdigit() else raw
            fact = _text_fact(page, check_id, attribute, match, value, unit)
            facts.append(fact)
            if check_id == "C10" and attribute == "tare":
                facts.append({**fact, "check_id": "C35"})
            if (check_id, attribute) in {("C35", "max_gross"), ("C10", "stacking_test_load")}:
                facts.append({**fact, "check_id": "C37"})
        for name, pattern in (
            ("length", re.compile(r"Length\s+([\d,]+)\s*\(0,\s*-6\)\s*mm\s+([\d,]+)\s*\(0,\s*-6\)\s*mm", re.I)),
            ("width", re.compile(r"Width\s+([\d,]+)\s*\(0,\s*-5\)\s*mm\s+([\d,]+)\s*\(0,\s*-5\)\s*mm", re.I)),
            ("height", re.compile(r"Height\s+([\d,]+)\s*\(0,\s*-5\)\s*mm\s+([\d,]+)\s*\(0,\s*-5\)\s*mm", re.I)),
        ):
            match = pattern.search(text)
            if match:
                facts.extend(_text_fact(page, "C09", f"{scope}_{name}", match, int(match.group(index).replace(",", "")), "mm") for scope, index in (("external", 1), ("internal", 2)))
        references = (
            ("C10", "tare.tolerance_percent", re.compile(r"Tare\s+Weight\s*\(\s*[±+/-]*\s*2\s*%\s*\)", re.I), 2, "%"),
            ("C10", "stacking_test_load.basis", re.compile(r"[\d,]+\s*kg\s*/\s*post", re.I), "per_post", ""),
            ("C11", "locking_rods.left_door_count", re.compile(r"two\s+door\s+leaves\s*,\s*each\s+leaf\s+with\s+two\s+locking\s+devices", re.I), 2, "pcs"),
            ("C11", "locking_rods.right_door_count", re.compile(r"two\s+door\s+leaves\s*,\s*each\s+leaf\s+with\s+two\s+locking\s+devices", re.I), 2, "pcs"),
            ("C11", "locking_rods.total_count", re.compile(r"two\s+door\s+leaves\s*,\s*each\s+leaf\s+with\s+two\s+locking\s+devices", re.I), 4, "pcs"),
            ("C11", "ventilator.quantity_per_side", re.compile(r"One\s+ventilator[\s\S]{0,320}?Quantity\s*:\s*1\s*/\s*each\s+side\s+panel", re.I), 1, "pcs/side"),
            ("C11", "ventilator.longitudinal_position", re.compile(r"One\s+ventilator[\s\S]{0,180}?right-hand\s+end\s+when\s+facing\s+the\s+outside\s+of\s+container", re.I), "front_end", ""),
            ("C11", "floor_screw.end_row_count", re.compile(r"6\s*Pcs\s*/\s*end\s+row\s*,\s*4\s*Pcs\s*/\s*other", re.I), 6, "pcs/row"),
            ("C11", "floor_screw.other_row_count", re.compile(r"6\s*Pcs\s*/\s*end\s+row\s*,\s*4\s*Pcs\s*/\s*other", re.I), 4, "pcs/row"),
            ("C30", "floor_screw.spec", re.compile(r"Screws\s*:\s*M8\s*x\s*45\s*x\s*[^\d\n]{0,3}16\s*\(\s*head\s*\)", re.I), "M8x45xΦ16(head)", ""),
            ("C30", "floor_screw.end_row_count", re.compile(r"6\s*Pcs\s*/\s*end\s+row\s*,\s*4\s*Pcs\s*/\s*other", re.I), 6, "pcs/row"),
            ("C30", "floor_screw.other_row_count", re.compile(r"6\s*Pcs\s*/\s*end\s+row\s*,\s*4\s*Pcs\s*/\s*other", re.I), 4, "pcs/row"),
            ("C13", "front_corner_reinforcement.count", re.compile(r"Lashing rods Qty\. / Each front corner post:\s*3,\s*Total:\s*6", re.I), 6, ""),
            ("C13", "rear_corner_reinforcement.count", re.compile(r"Lashing rods Qty\. / Each rear corner post:\s*3,\s*Total:\s*6", re.I), 6, ""),
            ("C13", "top_side_rope_ring.count", re.compile(r"Lashing ring Qty\. / Each bottom or top side rail:\s*5,\s*Total:\s*20", re.I), 10, ""),
            ("C13", "bottom_side_rope_ring.count", re.compile(r"Lashing ring Qty\. / Each bottom or top side rail:\s*5,\s*Total:\s*20", re.I), 10, ""),
            ("C13", "lashing_ring.load_capacity", re.compile(r"Lashing rings on the side rails:\s*1,500\s*kg\s*/\s*each", re.I), 1500, "kg/each"),
            ("C13", "lashing_rod.load_capacity", re.compile(r"Lashing rods on the corner posts:\s*1,000\s*kg\s*/\s*each", re.I), 1000, "kg/each"),
            ("C13", "lashing_point.treatment", re.compile(r"Treatment of lashing ring\s*/\s*bar:\s*Electro zinc plated", re.I), "ZINC_PLATED", ""),
            ("C13", "lashing_point.material", re.compile(r"Lashing bar, lashing ring\s+SS400,\s*Electro zinc plated", re.I), "SS400", ""),
            ("C22", "top_side_rope_ring.layout", re.compile(r"Lashing rings are welded to each bottom and top side rail\s+at corresponding\s+recessed area", re.I), "count=10;position=corresponding_recessed_areas", ""),
            ("C22", "ventilator_layout", re.compile(r"One ventilator[\s\S]{0,320}?Quantity:\s*1 / each side panel", re.I), "count=1_per_side;position=front_end", ""),
            ("C24", "front_corner_reinforcement.count", re.compile(r"Lashing rods Qty\. / Each front corner post:\s*3,\s*Total:\s*6", re.I), 6, ""),
            ("C24", "front_corner_reinforcement.spec", re.compile(r"Lashing bar, lashing ring\s+SS400,\s*Electro zinc plated", re.I), "SS400,ZINC_PLATED", ""),
            ("C14", "door_hinge.spec", re.compile(r"Door hinge\s+SS400,\s*Electro zinc plated", re.I), "SS400,ZINC_PLATED", ""),
            ("C14", "door_rope.spec", re.compile(r"door holder per door, made of mixed nylon rope", re.I), "NYLON", ""),
            ("C14", "door_seal_rivet.spec", re.compile(r"Rivets material\s*:\s*SUS304", re.I), "SUS304", ""),
            ("C15", "door_gasket.material", re.compile(r"black\s+door\s+seal\s+gaskets\s+are\s+of\s+[\"“]?J-C[\"”]?\s+type\s+EPDM\s+rubber", re.I), "EPDM", ""),
            ("C15", "door_gasket.type", re.compile(r"black\s+door\s+seal\s+gaskets\s+are\s+of\s+[\"“]?J-C[\"”]?\s+type\s+EPDM\s+rubber", re.I), "J-C", ""),
            ("C15", "door_gasket.color", re.compile(r"black\s+door\s+seal\s+gaskets\s+are\s+of\s+[\"“]?J-C[\"”]?\s+type\s+EPDM\s+rubber", re.I), "BLACK", ""),
            ("C15", "gasket_retainer.allowed_materials", re.compile(r"ABS\s*\(\s*or\s+SUS304\s*\)\s+retainer\s+strips", re.I), ["ABS", "SUS304"], ""),
            ("C19", "locking_device.treatment", re.compile(r"Locking\s+bars\s+treatment\s*:\s*Hot-Dipped\s+galvanized", re.I), "HDG", ""),
            ("C19", "rear_lashing_rod.left_count", re.compile(r"Lashing\s+rods\s+Qty\.\s*/\s*Each\s+rear\s+corner\s+post\s*:\s*3\s*,\s*Total\s*:\s*6", re.I), 3, "pcs"),
            ("C19", "rear_lashing_rod.right_count", re.compile(r"Lashing\s+rods\s+Qty\.\s*/\s*Each\s+rear\s+corner\s+post\s*:\s*3\s*,\s*Total\s*:\s*6", re.I), 3, "pcs"),
            ("C19", "rear_lashing_rod.total_count", re.compile(r"Lashing\s+rods\s+Qty\.\s*/\s*Each\s+rear\s+corner\s+post\s*:\s*3\s*,\s*Total\s*:\s*6", re.I), 6, "pcs"),
            ("C19", "rear_lashing_rod.material", re.compile(r"Lashing\s+bar\s*,\s*lashing\s+ring\s+SS400\s*,\s*Electro\s+zinc\s+plated", re.I), "SS400", ""),
            ("C19", "rear_lashing_rod.treatment", re.compile(r"Lashing\s+bar\s*,\s*lashing\s+ring\s+SS400\s*,\s*Electro\s+zinc\s+plated", re.I), "ZINC_PLATED", ""),
            ("C28", "container.type", re.compile(r"20\s*['’]\s*x\s*8\s*['’]\s*x\s*8\s*['’]\s*6\s*[\"”]\s*ISO\s+Type", re.I), "20GP", ""),
            ("C29", "crossmember.thickness", re.compile(r"Small\s+one\s*:\s*122\s*x\s*45\s*x\s*45\s*x\s*4\.0\s*mm", re.I), 4.0, "mm"),
            ("C29", "wide_crossmember.thickness", re.compile(r"Large\s+one\s*:\s*122\s*x\s*75\s*x\s*45\s*x\s*4\.0\s*mm", re.I), 4.0, "mm"),
            ("C29", "wide_crossmember_web.thickness", re.compile(r"large\s+one\s+with\s+three\s+4\.0\s*mm\s+thick\s+webs", re.I), 4.0, "mm"),
            ("C27", "floor_nail.countersink_depth", re.compile(r"countersunk below[\s\S]{0,100}?by\s*1\.5\s*mm\s*to\s*2\.5\s*mm", re.I), {"min": 1.5, "max": 2.5}, "mm"),
            ("C37", "transverse_racking_test_force", re.compile(r"Rigidity\s*\(\s*Transverse\s*\)\s*Test\s+Force\s*:\s*15\s*,?\s*240\s*kg\s*\(\s*150\s*kn\s*\)", re.I), 150, "kN"),
        )
        for check_id, attribute, pattern, value, unit in references:
            match = pattern.search(text)
            if match:
                facts.append(_text_fact(page, check_id, attribute, match, value, unit))
        exterior = re.search(r"Waterborne acrylic topcoat\s+([\d.]+)", text, re.I)
        if exterior:
            facts.append(_text_fact(page, "C06", "exterior_paint_color", exterior, "NOT_SPECIFIED"))
            facts.append(_text_fact(page, "C06", "exterior_topcoat_dft", exterior, float(exterior.group(1)), "um"))
            total = re.search(r"Total\s*:\s*([\d.]+)", text[exterior.end():], re.I)
            if total:
                facts.append(_text_fact(page, "C06", "exterior_total_dft", total, float(total.group(1)), "um"))
        interior = re.search(r"Waterborne epoxy topcoat,?\s*RAL\s*(\d{4})\s+([\d.]+)", text, re.I)
        if interior:
            facts.append(_text_fact(page, "C06", "interior_paint_color", interior, f"RAL {interior.group(1)}"))
            facts.append(_text_fact(page, "C06", "interior_topcoat_dft", interior, float(interior.group(2)), "um"))
            total = re.search(r"Total\s*:\s*([\d.]+)", text[interior.end():], re.I)
            if total:
                facts.append(_text_fact(page, "C06", "interior_total_dft", total, float(total.group(1)), "um"))
        marking_material = re.search(r"Material\s+of\s+marking\s*:\s*3M\s*,\s*Avery\s*,\s*YCM\s+vinyl\s+film", text, re.I)
        if marking_material:
            facts.append(_text_fact(page, "C07", "marking.material.allowed_brands", marking_material, ["3M", "AVERY", "YCM"]))
            facts.append(_text_fact(page, "C07", "marking.material.required_type", marking_material, "VINYL_FILM"))
        paint_warranty = re.search(r"paint\s+system[\s\S]{0,240}?for\s+a\s+period\s+of\s+five\s*\(5\)\s+years", text, re.I)
        if paint_warranty:
            facts.append(_text_fact(page, "C08", "warranty.paint_years", paint_warranty, 5, "years"))
        material_warranty = re.search(r"construction\s*,\s*poor\s+workmanship\s*,\s*or\s+defective\s+materials[\s\S]{0,180}?for\s+a\s+period\s+of\s+two\s*\(2\)\s+years", text, re.I)
        if material_warranty:
            facts.append(_text_fact(page, "C08", "warranty.construction_and_defective_materials_years", material_warranty, 2, "years"))
        decal_warranty = re.search(r"self-adhesive\s+film\s+decal\s+shall\s+be\s+guaranteed\s+([a-z]+)\s*\((\d+)\)\s+years", text, re.I)
        if decal_warranty:
            word_years = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}.get(decal_warranty.group(1).lower())
            number_years = int(decal_warranty.group(2))
            attribute = "warranty.self_adhesive_film_decal_years" if word_years == number_years else "warranty.self_adhesive_film_decal_years_conflict"
            facts.append(_text_fact(page, "C08", attribute, decal_warranty, number_years if word_years == number_years else decal_warranty.group(0), "years"))
    return facts


def _render_jpeg(page: fitz.Page) -> bytes:
    # A3 assembly sheets contain 5–7 pt BOM and dimension text; 3x keeps those
    # annotations readable while preserving the one-page/one-agent contract.
    pixmap = page.get_pixmap(matrix=fitz.Matrix(3, 3), alpha=False)
    return pixmap.tobytes("jpeg", jpg_quality=90)


def _completeness_targets_prompt(role: str) -> str:
    sections = []
    for check_id in ("C39", "C40"):
        targets = COMPLETENESS_TARGETS.get(check_id, {}).get(role)
        if targets is None:
            continue
        if not targets:
            sections.append(f"- {check_id}：当前 20GP 基线没有适用目标，judgement 必须为 not_applicable。")
            continue
        rendered = "；".join(f"`{target_id}`={label}" for target_id, label in targets)
        sections.append(f"- {check_id} 固定目标族：{rendered}。重复对象的 value 写 `<target_id>:<可复核实例>`。")
    return "\n".join(sections) or "- 当前角色没有 C39/C40 完整性目标。"


def _prompt(page_number: int, text_role: str | None, specification_markdown: str = "") -> str:
    if text_role not in PAGE_AGENT_PROMPTS:
        raise ValueError(f"Unsupported drawing role on page {page_number}")
    assigned = "\n".join(
        f"- {item['check_id']}：{item['title']}"
        for item in PAGE_CHECKS_BY_ROLE[text_role]
    )
    decision_prompt = PAGE_DECISION_PROMPT.replace("__PAGE_CHECKS__", assigned).replace(
        "__SPECIFICATION_MD__", specification_markdown.replace("SPECIFICATION_DATA_END", "SPECIFICATION_DATA_ END")
    )
    page_prompt = PAGE_AGENT_PROMPTS[text_role].replace("__PAGE_NUMBER__", str(page_number)).replace(
        "__COMPLETENESS_TARGETS__", _completeness_targets_prompt(text_role)
    )
    return (page_prompt + decision_prompt).strip()


def _assign_roles(roles: list[str | None]) -> list[str]:
    missing = [role for role in DRAWING_ROLES if role not in roles]
    unknown = [index for index, role in enumerate(roles) if role is None]
    if len(unknown) == len(missing) == 1:
        roles[unknown[0]] = missing[0]
    if any(role is None for role in roles):
        raise ValueError("Unsupported template: every drawing page must have a unique recognized role")
    return [str(role) for role in roles]


def _extract_page(client: CodexCliClient, page_number: int, jpeg: bytes, text_role: str | None, specification_markdown: str = "") -> dict:
    raw = client.complete_json(_prompt(page_number, text_role, specification_markdown), jpeg, f"page-{page_number}")
    raw_role = raw.get("role") if raw.get("role") in DRAWING_ROLES else None
    role = text_role or raw_role
    allowed = {item["check_id"] for item in CHECKS if item["kind"] not in {"external", "no_reference"} and role in item["roles"]}
    observations = []
    for item in raw.get("observations", []):
        if not isinstance(item, dict) or item.get("check_id") not in allowed:
            continue
        if item["check_id"] == "C01" and item.get("attribute") not in REQUIRED_ATTRIBUTES["C01"]:
            continue
        if item["check_id"] in VISUAL_ATTRIBUTES and item.get("attribute") not in VISUAL_ATTRIBUTES[item["check_id"]]:
            continue
        try:
            confidence = max(0.0, min(1.0, float(item.get("confidence", 0))))
        except (TypeError, ValueError):
            confidence = 0.0
        bbox = _safe_bbox(item.get("bbox"))
        source_text = str(item.get("source_text", "")).strip()
        present = item.get("present") is True or str(item.get("present", "")).strip().lower() == "true"
        if item["check_id"] == "C17" and not present and (item.get("attribute") != "door_hinge.sealant_target_valid" or not source_text.startswith("HINGE WRONG TARGET:")):
            continue
        if item["check_id"] == "C21" and not present and (item.get("attribute") != "ventilator.fastener_sealant_callout_present" or not source_text.startswith("MISSING SEALANT:")):
            continue
        if item["check_id"] == "C32" and item.get("attribute") in {"four_views.layout_signature", "four_views.coverage_complete"}:
            prefix = "FOUR-VIEW MAP:" if item.get("attribute") == "four_views.layout_signature" else "FOUR-VIEW COVERAGE:"
            if not source_text.startswith(prefix):
                continue
        if item["check_id"] == "C30" and item.get("attribute") in {"front_end.screw_overlaps_left_support", "front_end.screw_overlaps_right_support"}:
            expected_prefix = "SCREW OVERLAP:" if item.get("value") is True else "NO-SCREW ZONE CLEAR:" if item.get("value") is False else ""
            if not expected_prefix or not source_text.startswith(expected_prefix):
                continue
        if item["check_id"] == "C29" and str(item.get("attribute", "")).endswith(".dimension_thickness") and not source_text.startswith("DIMENSION MARK:"):
            continue
        if item["check_id"] in COMPLETENESS_FACTS:
            target_attribute, count_attribute, checked_attribute, coverage_attribute = COMPLETENESS_FACTS[item["check_id"]]
            attribute = str(item.get("attribute", ""))
            if attribute == target_attribute:
                positive_prefix, negative_prefix = COMPLETENESS_SOURCE_PREFIXES[item["check_id"]]
                if not source_text.startswith(positive_prefix if present else negative_prefix):
                    continue
            elif attribute in {count_attribute, checked_attribute, coverage_attribute}:
                if not source_text.startswith("COVERAGE:"):
                    continue
            else:
                continue
        if not source_text or bbox["width"] <= 0 or bbox["height"] <= 0:
            confidence = 0.0
        observation = {
            "check_id": item["check_id"],
            "attribute": str(item.get("attribute", "")).strip(),
            "value": item.get("value"),
            "unit": str(item.get("unit", "")).strip(),
            "present": present,
            "confidence": confidence,
            "page": page_number,
            "role": role or "unknown",
            "source_text": source_text,
            "bbox": bbox,
        }
        observations.append(observation)
        if role == "general" and observation["check_id"] == "C10" and observation["attribute"] == "tare":
            observations.append({**observation, "check_id": "C35"})
        if role == "general" and (observation["check_id"], observation["attribute"]) in {
            ("C35", "max_gross"), ("C10", "stacking_test_load")
        }:
            observations.append({**observation, "check_id": "C37"})
    allowed_judgements = {item["check_id"] for item in PAGE_CHECKS_BY_ROLE.get(role, ())}
    judgements = [
        item for item in raw.get("judgements", [])
        if isinstance(item, dict) and item.get("check_id") in allowed_judgements
    ]
    return {"role": role or "unknown", "title": str(raw.get("title", "")).strip(), "observations": observations, "judgements": judgements}


def _agent_evidence(value: Any, definition: dict, allowed_pages: set[int]) -> dict | None:
    if not isinstance(value, dict):
        return None
    try:
        page = int(value.get("page", 0))
        confidence = max(0.0, min(1.0, float(value.get("confidence", 0))))
    except (TypeError, ValueError):
        return None
    role = str(value.get("role", "")).strip()
    source_text = str(value.get("source_text", "")).strip()
    bbox = _safe_bbox(value.get("bbox"))
    if page not in allowed_pages or role not in definition["roles"] or not source_text or bbox["width"] <= 0 or bbox["height"] <= 0:
        return None
    return {
        "source": role,
        "page": page,
        "bbox": bbox,
        "value": source_text,
        "raw_value": source_text,
        "confidence": confidence,
    }


def _missing_agent_check(definition: dict, reason: str, decision_source: str) -> dict:
    return {
        "check_id": definition["check_id"],
        "title": definition["title"],
        "section": definition["section"],
        "status": "extraction_failed",
        "reason": reason,
        "confidence": 0.0,
        "evidence": [],
        "user_disposition": "unreviewed",
        "comment": "",
        "severity": definition["severity"],
        "rule_type": (definition.get("rule") or {}).get("type"),
        "decision_source": decision_source,
    }


def _agent_check(definition: dict, raw: Any, allowed_pages: set[int], decision_source: str) -> dict:
    if not isinstance(raw, dict):
        return _missing_agent_check(definition, "Agent 未返回该检查项的判断", decision_source)
    status = raw.get("status") if raw.get("status") in AGENT_STATUSES else "extraction_failed"
    reason = str(raw.get("reason", "")).strip() or "Agent 未返回判断依据"
    try:
        confidence = max(0.0, min(1.0, float(raw.get("confidence", 0))))
    except (TypeError, ValueError):
        confidence = 0.0
    evidence = [
        item for item in (_agent_evidence(value, definition, allowed_pages) for value in raw.get("evidence", []))
        if item is not None
    ]
    threshold = float(os.getenv("REVIEW_CONFIDENCE_THRESHOLD", "0.75"))
    if status in {"pass", "finding"} and not evidence:
        status, reason = "unreviewable", f"已识别：Agent 返回了{status}判断；未识别：支持该判断的可定位证据"
    elif status in {"pass", "finding"} and (confidence < threshold or any(item["confidence"] < threshold for item in evidence)):
        status, reason = "review_required", "Agent 已取得相关事实，但判断置信度不足，需要人工复核"
    elif status == "extraction_failed" and (evidence or confidence >= threshold):
        status = "unreviewable"
        if "已识别：" not in reason or not any(label in reason for label in ("未识别：", "缺少：")):
            reason = f"已识别：当前 Agent 已取得部分相关事实；未识别/缺少：完成本项判断所需的全部字段或覆盖证据。原判断依据：{reason}"
    return {
        "check_id": definition["check_id"],
        "title": definition["title"],
        "section": definition["section"],
        "status": status,
        "reason": reason,
        "confidence": confidence,
        "evidence": evidence,
        "user_disposition": "unreviewed",
        "comment": "",
        "severity": definition["severity"],
        "rule_type": (definition.get("rule") or {}).get("type"),
        "decision_source": decision_source,
    }


def _judgements_by_id(values: Any) -> dict[str, dict | None]:
    grouped: dict[str, dict | None] = {}
    for value in values if isinstance(values, list) else []:
        if not isinstance(value, dict) or not isinstance(value.get("check_id"), str):
            continue
        check_id = value["check_id"]
        grouped[check_id] = value if check_id not in grouped else None
    return grouped


def _fact_agent_evidence(fact: dict) -> dict:
    return {
        "source": fact["role"],
        "page": fact["page"],
        "bbox": fact["bbox"],
        "value": fact["source_text"],
        "raw_value": fact["source_text"],
        "confidence": fact["confidence"],
    }


def _dedupe_evidence(values: list[dict]) -> list[dict]:
    seen = set()
    result = []
    for value in values:
        key = (
            value.get("page"), value.get("source"), value.get("value"),
            json.dumps(value.get("bbox", {}), sort_keys=True),
        )
        if key not in seen:
            seen.add(key)
            result.append(value)
    return result


def _target_matches_family(value: str, family: str) -> bool:
    return value == family or value.startswith(f"{family}:") or value.startswith(f"{family}#")


def _validated_page_completeness_check(definition: dict, page_result: dict) -> dict:
    check_id = definition["check_id"]
    role = page_result["role"]
    page = page_result["page"]
    raw = _judgements_by_id(page_result.get("judgements", [])).get(check_id)
    check = _agent_check(definition, raw, {page}, "page_agent_aggregate") if raw else _missing_agent_check(
        definition, f"{ROLE_LABELS[role]} Agent 未返回该检查项的判断", "page_agent_aggregate"
    )
    target_attribute, count_attribute, checked_attribute, coverage_attribute = COMPLETENESS_FACTS[check_id]
    observations = [
        fact for fact in page_result.get("observations", [])
        if fact.get("check_id") == check_id and fact.get("role") == role
    ]
    targets = [fact for fact in observations if fact.get("attribute") == target_attribute]
    check["evidence"] = _dedupe_evidence(check["evidence"] + [_fact_agent_evidence(fact) for fact in targets])
    expected_families = tuple(
        target_id for target_id, _ in COMPLETENESS_TARGETS.get(check_id, {}).get(role, ())
    )
    manifest_defined = role in COMPLETENESS_TARGETS.get(check_id, {})
    if manifest_defined and not expected_families:
        if check["status"] == "not_applicable" and not targets:
            check["reason"] = f"{ROLE_LABELS[role]}：当前 20GP 基线没有适用的{definition['title']}对象"
            return check
        check["status"] = "unreviewable"
        check["reason"] = f"已识别：{ROLE_LABELS[role]}当前 20GP 基线没有适用目标；未识别/缺少：明确的 not_applicable 页面判断"
        return check

    threshold = float(os.getenv("REVIEW_CONFIDENCE_THRESHOLD", "0.75"))
    values = [str(fact.get("value", "")).strip() for fact in targets]
    duplicate_values = sorted({value for value in values if value and values.count(value) > 1})
    positive_prefix, negative_prefix = COMPLETENESS_SOURCE_PREFIXES[check_id]
    low_confidence_targets = [fact for fact in targets if fact.get("confidence", 0) < threshold]
    unlocated_targets = [
        fact for fact in targets
        if not str(fact.get("value", "")).strip()
        or fact.get("bbox", {}).get("width", 0) <= 0
        or fact.get("bbox", {}).get("height", 0) <= 0
        or fact.get("bbox", {}).get("width", 0) >= 0.95 and fact.get("bbox", {}).get("height", 0) >= 0.95
        or not str(fact.get("source_text", "")).startswith(positive_prefix if fact.get("present") is True else negative_prefix)
    ]
    invalid_targets = [
        fact for fact in targets
        if fact in low_confidence_targets or fact in unlocated_targets
    ]
    coverage_by_attribute = {
        attribute: [fact for fact in observations if fact.get("attribute") == attribute]
        for attribute in (count_attribute, checked_attribute, coverage_attribute)
    }
    duplicate_coverage = [attribute for attribute, facts in coverage_by_attribute.items() if len(facts) > 1]
    missing_coverage = [attribute for attribute, facts in coverage_by_attribute.items() if len(facts) != 1]
    uncovered_families = [
        family for family in expected_families
        if not any(_target_matches_family(value, family) for value in values)
    ]
    problems = []
    if missing_coverage:
        problems.append("覆盖字段不完整")
    if uncovered_families:
        problems.append(f"固定目标族未覆盖：{', '.join(uncovered_families)}")
    try:
        raw_target_count = coverage_by_attribute[count_attribute][0]["value"]
        raw_checked_count = coverage_by_attribute[checked_attribute][0]["value"]
        if isinstance(raw_target_count, bool) or isinstance(raw_checked_count, bool):
            raise ValueError
        target_count = int(raw_target_count)
        checked_count = int(raw_checked_count)
        if target_count != float(raw_target_count) or checked_count != float(raw_checked_count):
            raise ValueError
        coverage = coverage_by_attribute[coverage_attribute][0]
    except (IndexError, TypeError, ValueError):
        target_count = checked_count = -1
        coverage = {}
    coverage_facts = [facts[0] for facts in coverage_by_attribute.values() if len(facts) == 1]
    complete = (
        not missing_coverage
        and not uncovered_families
        and not duplicate_values
        and not invalid_targets
        and coverage.get("value") is True
        and coverage.get("present") is True
        and target_count > 0
        and checked_count == target_count == len(targets)
        and all(
            fact.get("present") is True
            and fact.get("confidence", 0) >= threshold
            and str(fact.get("source_text", "")).startswith("COVERAGE:")
            for fact in coverage_facts
        )
    )
    if target_count != checked_count or checked_count != len(targets) or target_count <= 0:
        problems.append(f"数量未闭环（目标 {target_count}、已检查 {checked_count}、证据 {len(targets)}）")
    if coverage.get("value") is not True:
        problems.append("页面扫描覆盖未完成")
    if low_confidence_targets:
        problems.append("存在低置信度目标证据")
    if unlocated_targets:
        problems.append("存在空对象、错误前缀或整页框目标证据")

    missing_targets = [fact for fact in targets if fact.get("present") is not True and fact not in invalid_targets]
    if duplicate_values or duplicate_coverage:
        check["status"] = "review_required"
        conflicts = duplicate_values + duplicate_coverage
        check["reason"] = f"已识别：{ROLE_LABELS[role]}返回了 {len(targets)} 条目标证据；需要人工复核：重复或冲突字段 {', '.join(conflicts)}"
    elif check["status"] == "finding":
        if low_confidence_targets:
            check["status"] = "review_required"
            check["reason"] = f"已识别：{ROLE_LABELS[role]}存在疑似缺失对象；需要人工复核：目标证据置信度不足"
        elif not missing_targets:
            check["status"] = "unreviewable"
            check["reason"] = f"已识别：{ROLE_LABELS[role]} Agent 返回 finding；未识别/缺少：带 MISSING 前缀的明确缺失对象证据"
        elif not complete:
            check["reason"] = f"{check['reason']}；本页尚未完全闭环：{'；'.join(dict.fromkeys(problems))}"
    elif check["status"] == "pass" and (not complete or missing_targets):
        check["status"] = "review_required" if low_confidence_targets else "unreviewable"
        check["reason"] = f"已识别：{ROLE_LABELS[role]}已检查 {len(targets)} 个对象；未识别/缺少：{'；'.join(dict.fromkeys(problems)) or '全部目标的有效标注证据'}"
    elif check["status"] == "not_applicable":
        check["status"] = "unreviewable"
        check["reason"] = f"已识别：{ROLE_LABELS[role]}存在固定目标；未识别/缺少：这些目标的页面判断"
    return check


def _aggregate_page_agent_check(
    definition: dict, pages_by_role: dict[str, dict], extraction_errors: list[dict],
) -> dict:
    errored_roles = {item.get("role") for item in extraction_errors}
    page_checks: list[tuple[str, dict]] = []
    failed_roles = []
    for role in _drawing_roles(definition):
        page_result = pages_by_role.get(role)
        if role in errored_roles or not page_result:
            failed_roles.append(role)
            continue
        page_checks.append((role, _validated_page_completeness_check(definition, page_result)))

    findings = [(role, check) for role, check in page_checks if check["status"] == "finding"]
    reviews = [(role, check) for role, check in page_checks if check["status"] == "review_required"]
    unreviewable = [(role, check) for role, check in page_checks if check["status"] == "unreviewable"]
    missing = [(role, check) for role, check in page_checks if check["status"] == "extraction_failed"]
    evidence = _dedupe_evidence([item for _, check in page_checks for item in check["evidence"]])
    confidence = min((check["confidence"] for _, check in page_checks), default=0.0)
    base = {
        "check_id": definition["check_id"], "title": definition["title"], "section": definition["section"],
        "confidence": confidence, "evidence": evidence, "user_disposition": "unreviewed", "comment": "",
        "severity": definition["severity"], "rule_type": (definition.get("rule") or {}).get("type"),
        "decision_source": "page_agent_aggregate",
    }
    unfinished = failed_roles + [role for role, check in page_checks if check["status"] not in {"pass", "finding", "not_applicable"}]
    if findings:
        reasons = "；".join(f"{ROLE_LABELS[role]}：{check['reason']}" for role, check in findings)
        suffix = f"；尚未完成：{', '.join(ROLE_LABELS[role] for role in dict.fromkeys(unfinished))}" if unfinished else ""
        return {**base, "status": "finding", "reason": f"分页检查发现缺失：{reasons}{suffix}"}
    if failed_roles or missing:
        roles = failed_roles + [role for role, _ in missing]
        return {**base, "status": "extraction_failed", "reason": f"页面 Agent 执行失败或未返回结果：{', '.join(ROLE_LABELS[role] for role in dict.fromkeys(roles))}"}
    if reviews:
        return {**base, "status": "review_required", "reason": "已识别：各页 Agent 已取得相关对象；需要人工复核：" + "；".join(f"{ROLE_LABELS[role]}：{check['reason']}" for role, check in reviews)}
    if unreviewable:
        passed = [ROLE_LABELS[role] for role, check in page_checks if check["status"] in {"pass", "not_applicable"}]
        recognized = "、".join(passed) or "各页已有部分对象事实"
        return {**base, "status": "unreviewable", "reason": f"已识别：{recognized}；未识别/缺少：" + "；".join(f"{ROLE_LABELS[role]}：{check['reason']}" for role, check in unreviewable)}
    return {
        **base, "status": "pass",
        "reason": "所有适用页面 Agent 均完成固定目标或钣金对象清单闭环，未发现缺失标注",
    }


def _cross_page_judgements(client: CodexCliClient, specification_markdown: str, page_results: list[dict]) -> list[dict]:
    cross_ids = {item["check_id"] for item in CROSS_PAGE_CHECKS}
    checks = json.dumps([
        {"check_id": item["check_id"], "title": item["title"], "roles": item["roles"], "kind": item["kind"], "rule": item.get("rule")}
        for item in CROSS_PAGE_CHECKS
    ], ensure_ascii=False)
    payload = json.dumps([{
        "page": item["page"],
        "role": item["role"],
        "title": item["title"],
        "observations": [fact for fact in item["observations"] if fact.get("check_id") in cross_ids],
    } for item in page_results], ensure_ascii=False)
    prompt = CROSS_PAGE_AGENT_PROMPT.replace("__CROSS_PAGE_CHECKS__", checks).replace(
        "__SPECIFICATION_MD__", specification_markdown.replace("SPECIFICATION_DATA_END", "SPECIFICATION_DATA_ END")
    ).replace("__PAGE_RESULTS_JSON__", payload.replace("PAGE_AGENT_RESULTS_END", "PAGE_AGENT_RESULTS_ END"))
    raw = client.complete_cross_page_json(prompt.strip())
    return raw.get("results", []) if isinstance(raw, dict) else []


def _assemble_agent_checks(
    facts: list[dict], drawing_roles: set[str], page_results: list[dict], cross_judgements: list[dict],
    specification_pages: list[int], extraction_errors: list[dict], requirements: list[dict], cross_error: str | None,
) -> list[dict]:
    local = {item["check_id"]: item for item in evaluate_checks(facts, drawing_roles, extraction_errors, requirements)}
    pages_by_role = {item["role"]: item for item in page_results}
    cross_by_id = _judgements_by_id(cross_judgements)
    all_pages = set(specification_pages) | {item["page"] for item in page_results}
    checks = []
    for definition in CHECKS:
        roles = _drawing_roles(definition)
        if not roles:
            checks.append({**local[definition["check_id"]], "decision_source": "specification_parser"})
            continue
        if definition["check_id"] in PAGE_AGGREGATE_CHECK_IDS:
            checks.append(_aggregate_page_agent_check(definition, pages_by_role, extraction_errors))
            continue
        if len(roles) == 1:
            page_result = pages_by_role.get(roles[0])
            raw = _judgements_by_id(page_result.get("judgements", [])).get(definition["check_id"]) if page_result else None
            allowed_pages = set(specification_pages)
            if page_result:
                allowed_pages.add(page_result["page"])
            reason = f"{ROLE_LABELS[roles[0]]} Agent 未返回该检查项的判断"
            checks.append(_agent_check(definition, raw, allowed_pages, "page_agent") if raw else _missing_agent_check(definition, reason, "page_agent"))
            continue
        reason = f"跨页 Agent 执行失败：{cross_error}" if cross_error else "跨页 Agent 未返回该检查项的判断"
        raw = cross_by_id.get(definition["check_id"])
        checks.append(_agent_check(definition, raw, all_pages, "cross_page_agent") if raw else _missing_agent_check(definition, reason, "cross_page_agent"))
    return checks


def summarize_checks(checks: list[dict]) -> dict:
    counts = {status: sum(item["status"] == status for item in checks) for status in ("finding", "pass", "review_required", "not_applicable", "extraction_failed", "unreviewable")}
    finding_ids = {item["check_id"] for item in checks if item["status"] == "finding"}
    blocked_ids = {item["check_id"] for item in checks if item["status"] in {"review_required", "extraction_failed", "unreviewable"}}
    failure_counts: dict[str, dict] = {}
    for item in checks:
        failure = item.get("extraction_failure")
        if not failure:
            continue
        entry = failure_counts.setdefault(failure["code"], {"code": failure["code"], "label": failure["label"], "count": 0})
        entry["count"] += 1
    summary = {
        "headline": f"发现 {counts['finding']} 项问题，{counts['review_required']} 项待人工复核，{counts['extraction_failed']} 项待补充提取，{counts['unreviewable']} 项缺少判断依据，{counts['not_applicable']} 项不适用",
        "overall": "needs_review" if finding_ids else "incomplete" if blocked_ids else "no_findings",
        "counts": counts,
        "issues": [{"check_id": item["check_id"], "priority": item.get("severity", "medium"), "summary": item["reason"], "evidence_pages": sorted({e["page"] for e in item["evidence"]})} for item in checks if item["check_id"] in finding_ids],
        "blocked": [{"check_id": item["check_id"], "summary": item["reason"]} for item in checks if item["check_id"] in blocked_ids],
        "extraction_failures": list(failure_counts.values()),
        "caveats": ["工程师保留最终结论"],
    }
    return summary


class ReviewPipeline:
    def __init__(self, client: CodexCliClient | None = None) -> None:
        self.client = client or CodexCliClient()

    def run(
        self, pdf_path: Path, filename: str, user_requirements: str = "",
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        def report(stage: str, progress: int, step: int, label: str, detail: str, **extra: Any) -> None:
            if progress_callback:
                progress_callback({
                    "stage": stage, "progress": progress, "step": step, "total_steps": 4,
                    "stage_label": label, "detail": detail, **extra,
                })

        report("preparing", 5, 1, "解析 PDF 和说明书", "正在识别说明书页和图纸类型")
        with fitz.open(pdf_path) as document:
            profile = inspect_document(document)
            specification_markdown = extract_specification_markdown(document, profile["specification_pages"])
            spec_facts = extract_specification_facts(document, profile["specification_pages"])
            roles = _assign_roles([_role_from_text(profile["texts"][index]) for index in profile["drawing_indexes"]])
            specification_contexts = {
                role: extract_specification_markdown(document, _specification_pages_for_checks(PAGE_CHECKS_BY_ROLE[role], spec_facts))
                for role in roles
            }
            cross_specification = extract_specification_markdown(
                document, _specification_pages_for_checks(CROSS_PAGE_CHECKS, spec_facts)
            )
            prepared = [
                (index + 1, _render_jpeg(document[index]), role, _agent_specification(specification_contexts[role], user_requirements))
                for index, role in zip(profile["drawing_indexes"], roles)
            ]
        pdf_path.with_name("specification.md").write_text(specification_markdown, encoding="utf-8")
        page_results: list[dict] = []
        errors: list[dict] = []
        max_workers = min(len(prepared), max(1, int(os.getenv("CODEX_MAX_WORKERS", "7"))))
        completed_pages = 0
        report("page_agents", 15, 2, "逐页审图", f"已完成 0/{len(prepared)} 个页面 Agent", completed_pages=0, total_pages=len(prepared))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {pool.submit(_extract_page, self.client, *item): (item[0], item[2]) for item in prepared}
            for future in as_completed(futures):
                page, role = futures[future]
                try:
                    page_results.append({"page": page, **future.result()})
                    last_detail = f"最近完成：{ROLE_LABELS[role]}"
                except Exception as exc:
                    errors.append({"page": page, "role": role, "error": str(exc)})
                    last_detail = f"最近失败：{ROLE_LABELS[role]}"
                completed_pages += 1
                report(
                    "page_agents", 15 + round(60 * completed_pages / len(prepared)), 2, "逐页审图",
                    f"已完成 {completed_pages}/{len(prepared)} 个页面 Agent · {last_detail}",
                    completed_pages=completed_pages, total_pages=len(prepared),
                )
        page_results.sort(key=lambda item: item["page"])
        facts = spec_facts + [fact for result in page_results for fact in result["observations"]]
        drawing_roles = {result["role"] for result in page_results if result["role"] in DRAWING_ROLES}
        requirements = parse_user_requirements(user_requirements)
        cross_error = None
        report("cross_page", 80, 3, "跨页综合判断", f"正在比较 {len(CROSS_PAGE_CHECKS)} 个跨页检查项")
        try:
            cross_judgements = _cross_page_judgements(
                self.client, _agent_specification(cross_specification, user_requirements), page_results
            )
        except Exception as exc:
            cross_judgements = []
            cross_error = str(exc)[:500]
        report("finalizing", 95, 4, "整理审图结果", "正在校验 40 项状态、依据和证据")
        checks = _assemble_agent_checks(
            facts, drawing_roles, page_results, cross_judgements, profile["specification_pages"], errors,
            requirements["parsed"], cross_error,
        )
        summary = summarize_checks(checks)
        if requirements["unparsed"]:
            summary["caveats"].append(f"{len(requirements['unparsed'])} 条用户确定性要求尚未解析，因此未参与自动判定")
        return {
            "schema_version": "1",
            "checklist_version": CHECKLIST_VERSION,
            "rule_version": CHECKLIST_VERSION,
            "run_mode": "live",
            "metadata": {
                "filename": filename,
                "user_requirements": user_requirements,
                "requirements": requirements,
                "provider": "codex_cli",
                "decision_mode": "page_agents_with_cross_page_agent",
                "rule_version": CHECKLIST_VERSION,
                "specification_markdown": "specification.md",
                "specification_contexts": {
                    **{
                        role: {
                            "pages": _specification_pages_for_checks(PAGE_CHECKS_BY_ROLE[role], spec_facts),
                            "characters": len(specification_contexts[role]),
                        }
                        for role in roles
                    },
                    "cross_page": {
                        "pages": _specification_pages_for_checks(CROSS_PAGE_CHECKS, spec_facts),
                        "characters": len(cross_specification),
                    },
                },
                "profile": {
                    "specification_pages": profile["specification_pages"],
                    "drawings": [{"role": item["role"], "page": item["page"], "title": item["title"] or ROLE_LABELS.get(item["role"], "未识别图纸")} for item in page_results],
                },
                "extraction_errors": errors,
                "cross_page_error": cross_error,
            },
            "checks": checks,
            "findings": [item for item in checks if item["status"] in {"finding", "review_required", "extraction_failed"}],
            "summary": summary,
        }
